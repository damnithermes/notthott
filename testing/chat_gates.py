#!/usr/bin/env python3
"""chat_gates.py — the phase 0-2 gates for wow-chat (Notthott).

What this refuses:

  search-join        a known term returns its names, not NULL — the
                     contentless-FTS trap, asserted against the real query
  search-trap        the fixture really does return NULL when the rowid join
                     is skipped, so `search-join` cannot pass on an empty table
  search-wire        /search renders one results list with item links
  search-nameless    a NULL-named row never reaches a page
  item-golden        /item/868 is byte-identical to the frozen page
  item-sources       every stored source kind is named in SOURCE_SECTIONS, and
                     drops/vendors render in the contract's order even though
                     the fixture stores them out of order
  unknown-source-kind an unlisted source kind is named on the page instead of
                     a false "no source recorded" notice
  view-completeness  every schema id maps to blocks; unknown ids and unknown
                     block kinds raise instead of dumping raw JSON
  character-panel    /character/{slug} renders professions, the quest log and
                     its source, and never dates the capture with `.lastsynced`
  character-armory   a folder imported from the armory says the armory has no
                     quest log instead of printing a zero
  character-unknown  no quest file and no `.quests-source` reads as unknown, not
                     as armory, and an outdated capture is labelled
  character-slug     an unknown, empty or non-slug character path is a 404
  character-reputation a persisted reputation table renders faction, standing
                     and value; its absence is named as missing data
  character-reputation-file the dump's own `<given>-reputations.json` is read,
                     and it wins over a `reputation` key on the armory document
  tooltip            the tooltip endpoint is a fragment; the item page is not
  http-smoke         routes answer on a real socket, static files included
  imports            wow-chat imports stdlib and itself, nothing else
  unavailable        a missing read model is a 503, not a traceback

`--self-test` plants one defect per critical case in a throwaway copy and
requires the case to fail. A gate that cannot be shown to fail guards nothing.

Run: python3 testing/chat_gates.py            (fixture data, what CI runs)
     python3 testing/chat_gates.py --live     (also searches the live read model)
     python3 testing/chat_gates.py --write-golden   (deliberate golden change)
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import traceback
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODULE = ROOT / "wow-chat"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"
DEFAULT_CHARACTER_FIXTURE = ROOT / "testing" / "fixtures" / "character-state"
GOLDEN_ITEM = 868
ORDERING_ITEM = 4242
EXPECTED_SCHEMAS = ("search-results", "item-page", "item-tooltip",
                    "character-page", "not-found", "unavailable")
LOCAL_MODULES = {"search", "view", "render", "server", "character"}


class CaseFailure(Exception):
    def __init__(self, case, expected, got, artifact=None):
        super().__init__(case)
        self.case = case
        self.expected = expected
        self.got = got
        self.artifact = artifact


def sha256(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _fail(case, expected, got, artifact=None):
    raise CaseFailure(case, expected, got, artifact)


def _artifact(body, suffix=".html"):
    handle = tempfile.NamedTemporaryFile(prefix="chat-gate-", suffix=suffix,
                                         delete=False)
    handle.write(body)
    handle.close()
    return handle.name


def _get(port, path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), error.read()


class Context:
    def __init__(self, module_dir, fixture, server, view, search, html,
                 character_fixture=None, character=None):
        self.module_dir = module_dir
        self.fixture = fixture
        self.read_db = fixture / "read.db"
        self.character_fixture = character_fixture or DEFAULT_CHARACTER_FIXTURE
        self.server = server
        self.view = view
        self.search = search
        self.html = html
        self.character = character


# ---------------------------------------------------------------- search

def case_search_join(ctx):
    conn = ctx.search.connect(ctx.read_db)
    try:
        document = ctx.search.search(conn, "thunderfury")
    finally:
        conn.close()
    names = [entry.get("name") for entry in document["items"]]
    if not names:
        _fail("search-join", "at least one item for 'thunderfury'", "no rows")
    if any(not name for name in names):
        _fail("search-join", "every row carries a name", f"NULL names: {names}")
    ids = [entry["id"] for entry in document["items"]]
    if ids[:2] != [19019, 17802]:
        _fail("search-join", "exact match first, then the longer name",
              f"order {ids}")
    if not document["quests"]:
        _fail("search-join", "the quest index joins too", "no quest rows")


def case_search_trap(ctx):
    conn = ctx.search.connect(ctx.read_db)
    try:
        row = conn.execute(
            "SELECT rowid AS id, name FROM items_fts "
            "WHERE items_fts MATCH ? LIMIT 1", ('"thunderfury"',)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        _fail("search-trap", "a contentless hit", "no hit in items_fts")
    if row["name"] is not None:
        _fail("search-trap",
              "contentless FTS returns NULL for a selected column",
              f"got {row['name']!r} — the fixture is not contentless, so "
              "search-join proves nothing")


def case_search_nameless(ctx):
    conn = ctx.search.connect(ctx.read_db)
    try:
        nameless = conn.execute(
            "SELECT count(*) AS n FROM r_items WHERE name IS NULL OR name = ''"
        ).fetchone()["n"]
        document = ctx.search.search(conn, "thunder")
    finally:
        conn.close()
    if nameless == 0:
        _fail("search-nameless", "the fixture keeps a NULL-named row",
              "no nameless rows, so the check is blind")
    if any(not entry.get("name") for entry in document["items"]):
        _fail("search-nameless", "no nameless result", "a NULL name reached the document")


def case_search_wire(ctx):
    server = ctx.server.make_server("127.0.0.1", 0, ctx.read_db, ctx.read_db,
                                    quiet=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        status, _, body = _get(port, "/search?q=thunder")
        text = body.decode("utf-8")
        if status != 200:
            _fail("search-wire", "200 for /search", str(status))
        if "Thunderfury, Blessed Blade of the Windseeker" not in text:
            _fail("search-wire", "the matched name", text[:300])
        if 'href="/item/19019"' not in text or 'data-item-id="19019"' not in text:
            _fail("search-wire", "an item link to /item/19019", text[:600])
        if "None" in text:
            _fail("search-wire", "no NULL leaked as text", "page contains 'None'")
        short_status, _, short_body = _get(port, "/search?q=th")
        if short_status != 200 or b"at least 3 characters" not in short_body:
            _fail("search-wire", "a short term gets a notice",
                  f"{short_status} {short_body[:200]!r}")
        empty_status, _, empty_body = _get(port, "/search?q=zzzznotathing")
        if empty_status != 200 or b"No results" not in empty_body:
            _fail("search-wire", "an unmatched term gets an empty state",
                  f"{empty_status} {empty_body[:200]!r}")
        for hostile in ("*", '"', "OR", "NEAR(", "-", "%"):
            status, _, body, _ = ctx.server.respond(
                "/search", {"q": [hostile]}, ctx.read_db, ctx.read_db)
            if status != 200:
                _fail("search-wire", f"200 for {hostile!r} (user input)", f"{status}")
            if b"Traceback" in body:
                _fail("search-wire", f"no traceback for {hostile!r}", body[:200])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


# ---------------------------------------------------------------- item page

def case_item_golden(ctx):
    status, content_type, body, _ = ctx.server.respond(
        f"/item/{GOLDEN_ITEM}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("item-golden", "200 for the golden item", f"{status} {body[:200]!r}")
    golden_path = ctx.fixture / "golden" / f"item-{GOLDEN_ITEM}.html"
    if not golden_path.is_file():
        _fail("item-golden", f"a frozen page at {golden_path.name}", "missing")
    expected = golden_path.read_bytes()
    if body != expected:
        artifact = _artifact(body)
        _fail("item-golden",
              f"sha256 {sha256(expected)} ({len(expected)} bytes)",
              f"sha256 {sha256(body)} ({len(body)} bytes)",
              artifact)
    if content_type != "text/html; charset=utf-8":
        _fail("item-golden", "text/html; charset=utf-8", content_type)


def case_item_sources(ctx):
    def page(item_id):
        status, _, body, _ = ctx.server.respond(f"/item/{item_id}", {},
                                             ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("item-sources", f"200 for item {item_id}", str(status))
        return body.decode("utf-8")

    def section(text, heading):
        marker = f"<h2>{heading} ("
        start = text.find(marker)
        if start < 0:
            _fail("item-sources", f"a {heading!r} section", text[:600])
        end = text.find("</section>", start)
        return text[start:end]

    def in_order(text, names, where):
        positions = []
        for name in names:
            index = text.find(name)
            if index < 0:
                _fail("item-sources", f"{name!r} in {where}", text[:600])
            positions.append(index)
        if positions != sorted(positions):
            _fail("item-sources", f"{where} order {names}",
                  f"{where} renders them in a different order")

    known = {kind for kind, _, _ in ctx.view.SOURCE_SECTIONS}
    conn = ctx.search.connect(ctx.read_db)
    try:
        stored_kinds = {row["kind"] for row in conn.execute(
            "SELECT DISTINCT kind FROM item_sources").fetchall()}
        ordered = [(row["kind"], row["name"], row["source_id"])
                   for row in ctx.search.item_sources(conn, ORDERING_ITEM)]
    finally:
        conn.close()
    unlisted = sorted(str(kind) for kind in stored_kinds - known)
    if unlisted:
        _fail("item-sources",
              "every stored source kind is named in view.SOURCE_SECTIONS",
              f"unlisted kinds: {unlisted}")
    expected_order = [
        ("drop", "Zeta Warden", 10),
        ("drop", "alpha beast", 30),
        ("drop", "Beta Beast", 20),
        ("vendor", "alpha vendor", 3999),
        ("vendor", "Alpha Vendor", 4000),
        ("vendor", "zeta Vendor", 4001),
    ]
    if ordered != expected_order:
        _fail("item-sources",
              f"item {ORDERING_ITEM} ignores storage order: {expected_order}",
              f"{ordered}")

    jerky = page(117)
    for heading in ("Sold by", "Found in objects", "Found in containers", "Crafted by"):
        if heading not in jerky:
            _fail("item-sources", f"{heading} on item 117", jerky[:600])
    thunderfury = page(19019)
    if "Rewarded by" not in thunderfury:
        _fail("item-sources", "Rewarded by on item 19019", thunderfury[:600])
    custodian = page(868)
    for heading in ("Dropped by (2)", "Sold by (2)"):
        if heading not in custodian:
            _fail("item-sources", f"{heading} on item 868", custodian[:600])
    in_order(section(custodian, "Dropped by"),
             ["Morgaine the Sly", "Brontus"], "item 868 drops")
    in_order(section(custodian, "Sold by"),
             ["Archibald Kava", "Varia Hardhide"], "item 868 vendors")
    ordering_page = page(ORDERING_ITEM)
    in_order(section(ordering_page, "Dropped by"),
             ["Zeta Warden", "alpha beast", "Beta Beast"], "item 4242 drops")
    in_order(section(ordering_page, "Sold by"),
             ["alpha vendor", "Alpha Vendor", "zeta Vendor"], "item 4242 vendors")


def case_unknown_source_kind(ctx):
    """A source kind SOURCE_SECTIONS does not name must be reported, not
    silently dropped, and never rendered as "no source recorded"."""
    with tempfile.TemporaryDirectory(prefix="chat-gates-unknown-") as tmp:
        fixture_copy = Path(tmp) / "fixture"
        shutil.copytree(ctx.fixture, fixture_copy)
        conn = sqlite3.connect(str(fixture_copy / "read.db"))
        try:
            conn.execute(
                "INSERT INTO item_sources (item_id, kind, source_id, name) "
                "VALUES (?, 'salvage', 1, 'Salvage Yard')",
                (GOLDEN_ITEM,))
            conn.commit()
        finally:
            conn.close()
        status, _, body, _ = ctx.server.respond(
            f"/item/{GOLDEN_ITEM}", {}, fixture_copy / "read.db",
            fixture_copy / "read.db")
        if status != 200:
            _fail("unknown-source-kind", f"200 for item {GOLDEN_ITEM}",
                  str(status))
        text = body.decode("utf-8")
        if "Source kind not displayed" not in text or "salvage" not in text:
            _fail("unknown-source-kind",
                  "'Source kind not displayed' naming 'salvage' on item "
                  f"{GOLDEN_ITEM}", text[:600])
        if "No drop, vendor or other source is recorded" in text:
            _fail("unknown-source-kind",
                  "no false 'no source recorded' notice", text[:600])


# ---------------------------------------------------------------- character

def _character_page(ctx, slug, path=None, fixture=None):
    status, _, body, _ = ctx.server.respond(
        path or f"/character/{slug}", {}, ctx.read_db, ctx.read_db,
        fixture or ctx.character_fixture)
    return status, body.decode("utf-8")


def case_character_panel(ctx):
    status, text = _character_page(ctx, "ada-lovelace")
    if status != 200:
        _fail("character-panel", "200 for a dump-backed character", f"{status}")
    for needle in ("Ada Lovelace", "Level 12", "Human Mage", "Alliance",
                   "Tailoring", "47 / 75", "Primary", "Secondary"):
        if needle not in text:
            _fail("character-panel", f"{needle!r} on the page", text[:800])
    for needle in ("A Threat Within", "Kobold Camp Cleanup",
                   "Completed quests (2)", "3 completed", "1 unresolved id",
                   "Source: an addon dump"):
        if needle not in text:
            _fail("character-panel", f"{needle!r} in the quest log", text[-1200:])
    if "999" in text:
        _fail("character-panel",
              "the page reads the contracted JSON, never <SLUG>-STATE-REPORT.md",
              "a report value (999) reached the page")
    # Two timestamps, two labels: the capture is identity.lastUpdated, and
    # `.lastsynced` is the import. Swapping them is the defect this catches.
    if "Captured 2026-11-30T11:30:00Z" not in text:
        _fail("character-panel", "the capture time, labelled as the capture",
              text[:800])
    if "imported 2026-11-30T12:00:00Z" not in text:
        _fail("character-panel", "the import time, labelled as the import",
              text[:800])
    if "Captured 2026-11-30T12:00:00Z" in text:
        _fail("character-panel",
              "the import time is never presented as the capture time",
              "`.lastsynced` was used as the capture")
    if "Cached character state, not a live view" not in text:
        _fail("character-panel", "an explicit cached-not-live label", text[:600])
    if "None" in text:
        _fail("character-panel", "no NULL leaked as text", "page contains 'None'")
    # Determinism: the same folder renders the same bytes twice.
    _, again = _character_page(ctx, "ada-lovelace")
    if again != text:
        _fail("character-panel", "a byte-identical second render",
              "the page changed between renders")
    # The page needs the state folder, not either database.
    status, _, body, _ = ctx.server.respond(
        "/character/ada-lovelace", {}, ctx.fixture / "missing.db",
        ctx.fixture / "missing.db", ctx.character_fixture)
    if status != 200:
        _fail("character-panel",
              "200 with no database: character state is not the read model",
              f"{status} {body[:200]!r}")


def case_character_armory(ctx):
    status, text = _character_page(ctx, "grace-hopper")
    if status != 200:
        _fail("character-armory", "200 for an armory-only character", f"{status}")
    if "The armory has no quest log" not in text:
        _fail("character-armory", "the armory caveat", text[-1000:])
    for lie in ("0 quests", "Completed quests (0)", "records no completed quests",
                "has completed none of"):
        if lie in text:
            _fail("character-armory",
                  "an empty quest list is never rendered as a count",
                  f"the page says {lie!r}")
    if "Grace Hopper" not in text or "Mining" not in text:
        _fail("character-armory", "identity and professions still render",
              text[:600])


def case_character_unknown(ctx):
    status, text = _character_page(ctx, "alan-turing")
    if status != 200:
        _fail("character-unknown", "200 for a character with no quest file",
              f"{status}")
    if "unrecorded" not in text:
        _fail("character-unknown",
              "an absent .quests-source reads as unknown", text[-1000:])
    if "The armory has no quest log" in text:
        _fail("character-unknown",
              "absence of .quests-source is not reported as armory", text[-800:])
    if "marked outdated" not in text:
        _fail("character-unknown", "the outdated capture is labelled",
              text[-800:])
    # A quest file with no `.quests-source` is real state (the live tree has
    # one): the quests render and the marker's absence is named, not guessed.
    status, text = _character_page(ctx, "hedy-lamarr")
    if status != 200:
        _fail("character-unknown", "200 for a quest file with no marker",
              f"{status}")
    for needle in ("Completed quests (1)", "A Threat Within",
                   "which import wrote it is unrecorded",
                   "1 unresolved id", "1 quest-table value"):
        if needle not in text:
            _fail("character-unknown", f"{needle!r} on the page", text[-1200:])
    if "Source: an addon dump" in text:
        _fail("character-unknown",
              "an unrecorded source is not claimed to be a dump", text[-800:])


def case_character_slug(ctx):
    for path in ("/character/", "/character", "/character/Ada-Lovelace",
                 "/character/no-such-guy", "/character/../../etc/passwd",
                 "/character/ada-lovelace/extra"):
        status, _, body, _ = ctx.server.respond(
            path, {}, ctx.read_db, ctx.read_db, ctx.character_fixture)
        if status != 404:
            _fail("character-slug", f"404 for {path!r}",
                  f"{status} {body[:200]!r}")
        if b"The read model" in body:
            _fail("character-slug", f"a page-shaped 404 for {path!r}", body[:200])
    status, _, body, _ = ctx.server.respond(
        "/character/ada-lovelace/", {}, ctx.read_db, ctx.read_db,
        ctx.character_fixture)
    if status != 200:
        _fail("character-slug", "200 for a trailing slash", f"{status}")


def case_character_reputation(ctx):
    """A `reputation` key on the armory document still renders, and its absence
    is named. The dump writes its own file (see character-reputation-file), so
    this covers the tolerated fallback instead of committing fake state."""
    slug = "ada-lovelace"
    with tempfile.TemporaryDirectory(prefix="chat-gates-reputation-") as tmp:
        copy = Path(tmp) / "state"
        shutil.copytree(ctx.character_fixture, copy)
        armory_path = copy / slug / f"wow-armory-{slug}.json"
        armory = json.loads(armory_path.read_text(encoding="utf-8"))
        armory["reputation"] = {
            "Stormwind": {"name": "Stormwind", "standing": "Honored",
                          "value": 7505, "ceiling": 12000},
            "Ironforge": {"name": "Ironforge", "standing": "Friendly",
                          "value": 5198, "ceiling": 6000},
        }
        armory_path.write_text(json.dumps(armory, indent=1) + "\n",
                               encoding="utf-8", newline="")
        status, text = _character_page(ctx, slug, fixture=copy)
        if status != 200:
            _fail("character-reputation", "200 with a reputation table",
                  f"{status}")
        for needle in ("Reputations (2)", "Stormwind", "Honored",
                       "7505 / 12000", "Ironforge", "Friendly", "5198 / 6000"):
            if needle not in text:
                _fail("character-reputation", f"{needle!r} in the table",
                      text[-1400:])
        if "No reputation table is recorded" in text:
            _fail("character-reputation",
                  "no absence notice when rows exist", text[-800:])
        if text.find("Ironforge") > text.find("Stormwind"):
            _fail("character-reputation",
                  "standing order: Friendly before Honored",
                  "Honored sorted before Friendly")
    _, absent = _character_page(ctx, "ada-lovelace")
    if "No reputation table is recorded" not in absent:
        _fail("character-reputation", "a named absence, not a silent gap",
              absent[-800:])


# ---------------------------------------------------------------- seams

def case_character_reputation_file(ctx):
    """`<given>-reputations.json` is the file a dump writes; the page reads it.

    The armory document also carries a `reputation` key here with a different
    faction, so this pins which of the two wins: the dedicated file.
    """
    slug = "ada-lovelace"
    with tempfile.TemporaryDirectory(prefix="chat-gates-repfile-") as tmp:
        copy = Path(tmp) / "state"
        shutil.copytree(ctx.character_fixture, copy)
        folder = copy / slug
        (folder / "ada-reputations.json").write_text(json.dumps({
            "Ironforge": {"name": "Ironforge", "standing": "Friendly",
                          "value": 5198, "ceiling": 6000},
            "Stormwind": {"name": "Stormwind", "standing": "Honored",
                          "value": 7505, "ceiling": 12000},
        }, indent=1) + "\n", encoding="utf-8", newline="")
        armory_path = folder / f"wow-armory-{slug}.json"
        armory = json.loads(armory_path.read_text(encoding="utf-8"))
        armory["reputation"] = {"Darnassus": {"name": "Darnassus",
                                             "standing": "Neutral", "value": 1}}
        armory_path.write_text(json.dumps(armory, indent=1) + "\n",
                               encoding="utf-8", newline="")
        status, text = _character_page(ctx, slug, fixture=copy)
        if status != 200:
            _fail("character-reputation-file", "200 with a persisted table",
                  f"{status}")
        for needle in ("Reputations (2)", "Ironforge", "5198 / 6000",
                       "Stormwind", "7505 / 12000"):
            if needle not in text:
                _fail("character-reputation-file", f"{needle!r} in the table",
                      text[-1200:])
        if "Darnassus" in text:
            _fail("character-reputation-file",
                  "the dump's file wins over the armory key", text[-1200:])
        if "No reputation table is recorded" in text:
            _fail("character-reputation-file", "no absence notice when rows exist",
                  text[-800:])
        if text.find("Ironforge") > text.find("Stormwind"):
            _fail("character-reputation-file",
                  "standing order: Friendly before Honored",
                  "Honored sorted before Friendly")


def case_view_completeness(ctx):
    for schema in EXPECTED_SCHEMAS:
        if schema not in ctx.view.SCHEMAS:
            _fail("view-completeness", f"schema {schema!r} mapped", "missing")
    conn = ctx.search.connect(ctx.read_db)
    try:
        item = ctx.search.item(conn, GOLDEN_ITEM)
        sources = ctx.search.item_sources(conn, GOLDEN_ITEM)
        counts = ctx.search.counts(conn)
    finally:
        conn.close()
    documents = {
        "search-results": {"term": "thunder", "items": [], "quests": [],
                           "npcs": [], "counts": counts, "built_at": ""},
        "item-page": {"item": item, "sources": sources, "counts": counts,
                      "built_at": ""},
        "item-tooltip": {"item": item},
        "character-page": ctx.character.load("ada-lovelace",
                                           ctx.character_fixture),
        "not-found": {"what": "item", "id": 999999, "counts": counts,
                      "built_at": ""},
        "unavailable": {"notice": "gone", "counts": {}, "built_at": ""},
    }
    for schema, document in documents.items():
        try:
            blocks = ctx.view.blocks(schema, document)
            rendered = ctx.html.render(blocks,
                                       fragment=(schema == "item-tooltip"))
        except Exception as exc:
            _fail("view-completeness", f"{schema} renders", repr(exc))
        if not blocks or not rendered:
            _fail("view-completeness", f"{schema} produces blocks", "empty")
    try:
        ctx.view.blocks("no-such-schema", {})
    except KeyError:
        pass
    else:
        _fail("view-completeness", "an unknown schema id raises",
              "it returned blocks")
    try:
        ctx.html.render([{"kind": "no-such-block"}], fragment=True)
    except KeyError:
        pass
    else:
        _fail("view-completeness", "an unknown block kind raises",
              "it rendered")


def case_tooltip(ctx):
    status, _, body, _ = ctx.server.respond(f"/item/{GOLDEN_ITEM}/tooltip", {},
                                         ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("tooltip", "200 for the golden tooltip", str(status))
    if not text.lstrip().startswith('<div class="wow-tooltip"'):
        _fail("tooltip", "a tooltip fragment", text[:200])
    if "<html" in text:
        _fail("tooltip", "no page shell in the fragment", "found <html")
    if "Ardent Custodian" not in text:
        _fail("tooltip", "the item name", text[:200])
    missing, _, _, _ = ctx.server.respond("/item/999999/tooltip", {},
                                       ctx.read_db, ctx.read_db)
    if missing != 404:
        _fail("tooltip", "404 for an unknown item", str(missing))


def case_http_smoke(ctx):
    server = ctx.server.make_server("127.0.0.1", 0, ctx.read_db, ctx.read_db,
                                    quiet=True,
                                    character_dir=ctx.character_fixture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        for path, expected_status, needle in (
            ("/", 200, b"Search"),
            ("/search?q=custodian", 200, b"Ardent Custodian"),
            ("/item/868", 200, b"Dropped by"),
            ("/item/868/tooltip", 200, b"wow-tooltip"),
            ("/character/ada-lovelace", 200, b"Professions and skills"),
            ("/character/grace-hopper", 200, b"The armory has no quest log"),
            ("/character/nobody-here", 404, b"Not found"),
            ("/static/style.css", 200, b"--gold"),
            ("/static/tooltip.js", 200, b"data-item-id"),
            ("/healthz", 200, b"ok"),
            ("/static/../server.py", 404, b""),
            ("/nope", 404, b"Not found"),
            ("/item/999999", 404, b"No item"),
        ):
            status, _, body = _get(port, path)
            if status != expected_status:
                _fail("http-smoke", f"{expected_status} for {path}",
                      f"{status} {body[:160]!r}")
            if needle and needle not in body:
                _fail("http-smoke", f"{needle!r} in {path}", body[:200])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def case_unavailable(ctx):
    missing = ctx.fixture / "does-not-exist.db"
    status, _, body, _ = ctx.server.respond("/search", {"q": ["thunder"]},
                                            missing, missing)
    if status != 503:
        _fail("unavailable", "503 for a missing read model", str(status))
    if b"The read model is unavailable" not in body:
        _fail("unavailable", "a named refusal page", body[:200])
    for path in ("/item/868", "/item/868/tooltip"):
        status, _, body, _ = ctx.server.respond(path, {}, missing, missing)
        if status != 503:
            _fail("unavailable", f"503 for {path} with no database", str(status))
    if missing.exists():
        _fail("unavailable", "a missing database stays missing",
              f"the server created {missing}")
    for path in ("/static/style.css", "/healthz"):
        status, _, _, _ = ctx.server.respond(path, {}, missing, missing)
        if status != 200:
            _fail("unavailable", f"{path} does not need the database", str(status))


def case_imports(ctx):
    allowed = set(sys.stdlib_module_names) | LOCAL_MODULES
    violations = []
    for path in sorted(ctx.module_dir.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            _fail("imports", f"{path.name} parses", repr(exc))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name not in allowed:
                    violations.append(f"{path.relative_to(ctx.module_dir)}:{node.lineno}: {name}")
    if violations:
        _fail("imports", "stdlib and local modules only", "; ".join(violations))


CASES = (
    ("search-join", case_search_join),
    ("search-trap", case_search_trap),
    ("search-nameless", case_search_nameless),
    ("search-wire", case_search_wire),
    ("item-golden", case_item_golden),
    ("item-sources", case_item_sources),
    ("unknown-source-kind", case_unknown_source_kind),
    ("character-panel", case_character_panel),
    ("character-armory", case_character_armory),
    ("character-unknown", case_character_unknown),
    ("character-slug", case_character_slug),
    ("character-reputation", case_character_reputation),
    ("character-reputation-file", case_character_reputation_file),
    ("view-completeness", case_view_completeness),
    ("tooltip", case_tooltip),
    ("http-smoke", case_http_smoke),
    ("unavailable", case_unavailable),
    ("imports", case_imports),
)


# ---------------------------------------------------------------- live probe

def live_probe(ctx):
    read_db, kb_db = ctx.server.search.default_paths()
    if not Path(read_db).is_file():
        print(f"live: skipped — no read model at {read_db}")
        return
    conn = ctx.search.connect(read_db)
    try:
        for term in ("thunderfury", "sulfuras", "arcanite"):
            document = ctx.search.search(conn, term, limit=3)
            names = [entry["name"] for entry in document["items"]]
            print(f"live: {term!r} -> {document.get('total', 0)} hit(s); {names}")
        item = ctx.search.item(ctx.search.connect(kb_db), 19019)
        sources = ctx.search.item_sources(ctx.search.connect(kb_db), 19019)
        print(f"live: item 19019 -> {item['name'] if item else None}; "
              f"{len(sources)} source row(s)")
    finally:
        conn.close()


# ---------------------------------------------------------------- runner

def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--module-dir", default=str(DEFAULT_MODULE))
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--character-fixture", default=str(DEFAULT_CHARACTER_FIXTURE),
                        help="character state folders for the character panel")
    parser.add_argument("--only", default="", help="comma-separated case names")
    parser.add_argument("--write-golden", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def load_context(module_dir, fixture, character_fixture=None):
    module_dir = Path(module_dir).resolve()
    fixture = Path(fixture).resolve()
    character_fixture = (Path(character_fixture).resolve() if character_fixture
                         else DEFAULT_CHARACTER_FIXTURE)
    sys.path.insert(0, str(module_dir))
    import character  # noqa: E402
    import server  # noqa: E402
    import view  # noqa: E402
    import search  # noqa: E402
    from render import html as html_render  # noqa: E402
    return Context(module_dir, fixture, server, view, search, html_render,
                   character_fixture=character_fixture, character=character)


def write_golden(ctx):
    status, _, body, _ = ctx.server.respond(f"/item/{GOLDEN_ITEM}", {},
                                         ctx.read_db, ctx.read_db)
    if status != 200:
        print(f"FAIL write-golden: status {status}")
        return 1
    golden_dir = ctx.fixture / "golden"
    golden_dir.mkdir(parents=True, exist_ok=True)
    path = golden_dir / f"item-{GOLDEN_ITEM}.html"
    path.write_bytes(body)
    print(f"wrote {path} ({len(body)} bytes, sha256 {sha256(body)})")
    return 0


def run_cases(ctx, only):
    selected = {name.strip() for name in only.split(",") if name.strip()}
    failures = 0
    for name, function in CASES:
        if selected and name not in selected:
            continue
        try:
            function(ctx)
        except CaseFailure as failure:
            failures += 1
            print(f"FAIL {failure.case}")
            print(f"  expected: {failure.expected}")
            print(f"  got:      {failure.got}")
            if failure.artifact:
                print(f"  artifact: {failure.artifact}")
        except Exception:
            failures += 1
            print(f"FAIL {name} (unexpected exception)")
            traceback.print_exc()
        else:
            print(f"PASS {name}")
    return failures


def fingerprint(ctx):
    fixture_sha = sha256(ctx.read_db.read_bytes()) if ctx.read_db.is_file() else "missing"
    golden = ctx.fixture / "golden" / f"item-{GOLDEN_ITEM}.html"
    golden_sha = sha256(golden.read_bytes()) if golden.is_file() else "missing"
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True, check=False).stdout.strip()
    except OSError:
        commit = "no-git"
    print(f"fingerprint: commit {commit or 'no-git'} · read model {fixture_sha} · "
          f"golden {golden_sha} · python {sys.version.split()[0]}")


def run_gate(module_dir, fixture, only):
    ctx = load_context(module_dir, fixture)
    return run_cases(ctx, only)


# ---------------------------------------------------------------- self-test

def _run_child(module_dir, fixture, case, character_fixture=None):
    command = [sys.executable, str(Path(__file__).resolve()),
               "--module-dir", str(module_dir), "--fixture", str(fixture),
               "--only", case]
    if character_fixture:
        command += ["--character-fixture", str(character_fixture)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def _plant(module_copy, filename, old, new):
    path = Path(module_copy) / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect, {filename} changed: {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def self_test(module_dir, fixture, character_fixture=None):
    """Copy the module, plant one defect per critical case, require a red case."""
    module_dir = Path(module_dir).resolve()
    fixture = Path(fixture).resolve()
    failures = 0
    with tempfile.TemporaryDirectory(prefix="chat-gates-selftest-") as tmp:
        tmp = Path(tmp)

        # 1. Drop the rowid join's name: search-join must go red.
        module_copy = tmp / "module-nojoin"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "search.py",
               "SELECT r.id AS id, r.name AS name, r.item_class AS item_class,",
               "SELECT r.id AS id, NULL AS name, r.item_class AS item_class,")
        code, output = _run_child(module_copy, fixture, "search-join")
        failures += _expect_red("search-join canary", code, output, "search-join")

        # 2. Tamper with the golden item: item-golden must go red.
        fixture_copy = tmp / "fixture-tampered"
        shutil.copytree(fixture, fixture_copy)
        conn = sqlite3.connect(str(fixture_copy / "read.db"))
        try:
            conn.execute("UPDATE items SET name = 'Tampered Custodian' WHERE id = ?",
                         (GOLDEN_ITEM,))
            conn.commit()
        finally:
            conn.close()
        code, output = _run_child(module_dir, fixture_copy, "item-golden")
        failures += _expect_red("item-golden canary", code, output, "item-golden")

        # 3. Drop a schema id: view-completeness must go red.
        module_copy = tmp / "module-noschema"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py", '    "not-found": not_found,\n', "")
        code, output = _run_child(module_copy, fixture, "view-completeness")
        failures += _expect_red("view-completeness canary", code, output,
                                "view-completeness")

        # 4. Drop a block renderer: view-completeness must go red as well.
        module_copy = tmp / "module-noblock"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "render/html.py", '    "notice": _notice,\n', "")
        code, output = _run_child(module_copy, fixture, "view-completeness")
        failures += _expect_red("block-renderer canary", code, output,
                                "view-completeness")

        # 5. Return sources in storage order: item-sources must go red.
        module_copy = tmp / "module-nosort"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "search.py",
               '        "ORDER BY kind, "\n'
               '        "CASE WHEN kind = \'drop\' AND chance IS NOT NULL THEN 0 ELSE 1 END, "\n'
               '        "CASE WHEN kind = \'drop\' THEN chance END DESC, "\n'
               '        "name COLLATE NOCASE, source_id",',
               '        "ORDER BY rowid",')
        code, output = _run_child(module_copy, fixture, "item-sources")
        failures += _expect_red("source-order canary", code, output,
                                "item-sources")

        # 6. Drop the unlisted-kind notice: unknown-source-kind must go red.
        module_copy = tmp / "module-nokind"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               "    if unlisted:\n", "    if False:\n")
        code, output = _run_child(module_copy, fixture, "unknown-source-kind")
        failures += _expect_red("unlisted-kind canary", code, output,
                                "unknown-source-kind")

        # 7. Drop the armory caveat: an armory-only folder must stop reading as
        # "unknown source" and the character-armory case must go red, because
        # the page would then be free to render an empty quest list as a zero.
        module_copy = tmp / "module-nocaveat"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "character.py",
               '    if source == "armory":', '    if False:')
        code, output = _run_child(module_copy, fixture, "character-armory",
                                  character_fixture)
        failures += _expect_red("armory-caveat canary", code, output,
                                "character-armory")

        # 8. Ignore the dump's own reputation file: character-reputation-file
        # must go red, or the page could show an armory key while the table the
        # dump persisted sits unread beside it.
        module_copy = tmp / "module-norepfile"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "character.py",
               '    reputations = _json(folder / f"{slug.split(\'-\')[0]}-reputations.json")',
               "    reputations = None")
        code, output = _run_child(module_copy, fixture, "character-reputation-file",
                                  character_fixture)
        failures += _expect_red("reputation-file canary", code, output,
                                "character-reputation-file")

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print("PASS self-test: every planted defect failed its case (8)")
    return 0


def _expect_red(label, code, output, case):
    if code == 0:
        print(f"FAIL {label}: exit 0, the gate did not catch it")
        print(output.strip()[:600])
        return 1
    if f"FAIL {case}" not in output:
        print(f"FAIL {label}: red for the wrong reason")
        print(output.strip()[:600])
        return 1
    print(f"PASS {label}: {case} went red")
    return 0


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test(args.module_dir, args.fixture, args.character_fixture)
    ctx = load_context(args.module_dir, args.fixture, args.character_fixture)
    if args.write_golden:
        return write_golden(ctx)
    failures = run_cases(ctx, args.only)
    if args.live:
        live_probe(ctx)
    if failures:
        print(f"FAIL — {failures} case(s) failed")
        return 1
    fingerprint(ctx)
    print("PASS — all chat gates green")
    return 0


if __name__ == "__main__":
    sys.exit(main())
