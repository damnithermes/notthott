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
  quest-detail       /quest/{id} states objectives, rewards, requirements and
                     the chain, keeps the stored objective order, and names the
                     turn-in fee it cannot know instead of inventing one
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
  upload-plan        /upload reads a real capture in memory and lists every
                     character in it; nothing is stored and nothing is written
  upload-refusals    every hostile dump produces its named refusal as a page,
                     never a traceback and never an unbounded read
  upload-bounds      the body, character-count, nesting-depth and wall-clock
                     caps each trip on a fixture built to exceed it
  upload-no-writes   the request path contains no write call, and a tree hash of
                     wow-character/ and the module is identical across requests
  upload-no-exec     no file under wow-chat — or the importer's reader — reaches
                     for eval/exec/compile/lupa; a dump is parsed as data only
  plan-page          /plan dispatches the real planner, renders the plan lines,
                     the book share, the snapshot age and the one-market caveat
  plan-golden        /plan is byte-identical to the frozen plan page
  plan-refusals      every named engine refusal is a page: the code from
                     AH-CONTRACT.md, a 409, no traceback, no guessed plan
  plan-report        /plan?report=1 renders the report's headline and the
                     report's own `as_of`, not the plan's snapshot block
  plan-crash         a planner that dies with a traceback on stderr is a 503
                     page: no traceback and none of the engine's internals
  plan-readonly      the dispatch is a list with --out on the null device, the
                     data root is unchanged across requests, and both wow-chat
                     connections are PRAGMA query_only
  flips-page         /flips draws the margin screen: cost, both nets, the purse
                     and market caps, the age and the professions' stats
  flips-refusals     a refused margin request is the engine's named code on a
                     409, never a table of unpriced crafts
  flip-scan-page     /flip-scan draws its matches and the floor it applied; an
                     empty screen says the filter found nothing
  vendor-watch-page  /vendor-watch draws the flips with the vendor source and
                     its own age; an undated price file is a named refusal
  screens-readonly   the three screens dispatch a list argv without --out and
                     leave the data root byte-identical
  tooltip            the tooltip endpoint is a fragment; the item page is not
  leveling-route     a level alone reaches the route page; no other character's
                     quest log is borrowed to fill the open-quests half
  leveling-quests    a supplied character turns the open-quest list on, from that
                     character's own completed-quests file
  leveling-refusals  every request refusal is a named code on a rendered page,
                     and a host with no route model refuses by name too
  leveling-turnins   turn-ins render from end-NPC spawns; a bad id list is a
                     named refusal and an unreadable pack is a page, not a crash
  leveling-golden    the leveling page is byte-identical to the frozen page
  http-smoke         routes answer on a real socket, static files included
  imports            wow-chat imports stdlib, itself, and the packages the
                     vendoring manifest names — nothing installed, ever
  unavailable        a missing read model is a 503, not a traceback
  doc-canary-count   the docs that document these two gates — the three
                     wow-chat docs and capability_gate's own docstring — quote
                     the number their tool plants today when they quote one at
                     all, so the prose cannot age in silence when a canary is
                     added

The leveling cases run the real `wow-leveling` CLIs against the committed
`gps-canary` and `quest-pack-canary` slices, with `NOTTHOTT_HOME` and
`WOW_FOREVER_POLESTAR_DATA` set per request. The vendored polestar checkout is
gitignored, so without those slices a clone could only ever test a refusal.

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
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODULE = ROOT / "wow-chat"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"
DEFAULT_CHARACTER_FIXTURE = ROOT / "testing" / "fixtures" / "character-state"
DEFAULT_DUMP_FIXTURE = ROOT / "testing" / "fixtures" / "dumps" / "HermesAddon-fixture.lua"
GPS_CANARY = ROOT / "testing" / "fixtures" / "gps-canary"
QUEST_PACK_CANARY = ROOT / "testing" / "fixtures" / "quest-pack-canary"
IMPORTER = ROOT / "wow-sync" / "router" / "scripts" / "wow_character_sync.py"
GOLDEN_ITEM = 868
GOLDEN_LEVELING = "leveling-48-alliance.html"
ORDERING_ITEM = 4242
PLAN_GOLDEN = "plan-canary.html"
EXPECTED_SCHEMAS = ("search-results", "item-page", "item-tooltip", "quest-page",
                    "character-page", "dump-plan", "leveling-plan",
                    "quest-endpoints", "drafted-guide", "wow-auction-plan/1",
                    "wow-auction-report/1", "wow-auction-flips/1",
                    "wow-auction-flip-scan/1", "wow-auction-vendor-watch/1",
                    "not-found", "unavailable")
LOCAL_MODULES = {"search", "view", "render", "server", "character", "dump",
                 "lua", "leveling", "drafted", "quest"}
EXEC_NAMES = {"eval", "exec", "compile", "__import__", "open"}
LUA_EVAL = ("loadstring", "load(", "dofile", "require(", "lupa")

import auction_plan_fixture as plan_fixture  # noqa: E402  (testing/ harness)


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
                 character_fixture=None, character=None, dump=None, lua=None,
                 dump_fixture=None, auction=None, quest=None):
        self.module_dir = module_dir
        self.fixture = fixture
        self.read_db = fixture / "read.db"
        self.character_fixture = character_fixture or DEFAULT_CHARACTER_FIXTURE
        self.server = server
        self.view = view
        self.search = search
        self.html = html
        self.character = character
        self.dump = dump
        self.lua = lua
        self.dump_fixture = Path(dump_fixture or DEFAULT_DUMP_FIXTURE)
        self.auction = auction
        self.quest = quest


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


# ---------------------------------------------------------------- upload

def _multipart(payload, boundary="chatgate"):
    body = (f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="dump"; '
            f'filename="HermesAddon.lua"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode() \
        + payload + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def _upload(ctx, body, content_type="text/plain"):
    response = ctx.server.upload_response(body, content_type)
    return response.status, response.body.decode("utf-8")


def _tree_digest(root):
    entries = {}
    root = Path(root)
    if not root.is_dir():
        return entries
    for path in sorted(root.rglob("*")):
        if path.is_file():
            entries[path.relative_to(root).as_posix()] = sha256(path.read_bytes())
    return entries


def case_upload_plan(ctx):
    """A real capture is read in memory: every character, nothing stored."""
    body = ctx.dump_fixture.read_bytes()
    status, text = _upload(ctx, body)
    if status != 200:
        _fail("upload-plan", "200 for a real capture", f"{status} {text[:300]}")
    for needle in ("Douglas Falcon", "Level 50", "Human Mage", "Characters (2)",
                   "633", "Nothing was stored"):
        if needle not in text:
            _fail("upload-plan", f"{needle!r} on the plan page", text[:1200])
    for lie in ("data-refusal=", "Traceback"):
        if lie in text:
            _fail("upload-plan", "no refusal on a readable dump", f"page says {lie!r}")
    if 'href="/character/' in text:
        _fail("upload-plan", "no link into the operator's state folders",
              "the plan page linked a wow-character folder")

    form = ctx.server.respond("/upload", {}, ctx.read_db, ctx.read_db,
                              ctx.character_fixture)
    if form.status != 200:
        _fail("upload-plan", "200 for the upload form", str(form.status))
    page = form.body.decode("utf-8")
    if 'method="post"' not in page or 'name="dump"' not in page:
        _fail("upload-plan", "the page carries the upload form", page[:600])

    # Determinism, and the form path agrees with the plain path.
    again = ctx.server.upload_response(body, "text/plain").body
    if again != ctx.server.upload_response(body, "text/plain").body:
        _fail("upload-plan", "a byte-identical second render", "the page changed")
    payload, content_type = _multipart(body)
    multipart = ctx.server.upload_response(payload, content_type).body
    if multipart != again:
        _fail("upload-plan", "the form path and the plain path agree",
              "the same dump rendered two different pages")


def _hostile_fixtures(ctx):
    """The adversarial set, each with the code it must be refused under."""
    lua = ctx.lua
    fixture = ctx.dump_fixture.read_bytes()
    return [
        ("truncated mid-table", fixture[: len(fixture) // 2], "text/plain",
         lua.UNPARSEABLE, 400),
        ("braces in an unterminated string",
         b'HermesAddonDB = {["characters"] = {["A-1"] = {["character"] = '
         b'{["name"] = "Dou{glas}}}}', "text/plain", lua.UNPARSEABLE, 400),
        ("50 MB of repeated keys",
         b'HermesAddonDB = {["characters"] = {' + b'["k"]=1,' * 6_500_000,
         "text/plain", lua.TOO_LARGE, 413),
        ("10,000-deep nesting",
         b"HermesAddonDB = " + b"{" * 10000 + b"}" * 10000 + b"\n",
         "text/plain", lua.TOO_DEEP, 422),
        ("non-UTF8 bytes",
         b'HermesAddonDB = {["characters"] = {["B\xff-1"] = {}}}\n',
         "text/plain", lua.UNPARSEABLE, 400),
        ("zero characters",
         b'HermesAddonDB = {["characters"] = {}}\n', "text/plain",
         lua.NO_CHARACTERS, 400),
        ("a million characters",
         b'HermesAddonDB = {["characters"] = {'
         + b",".join(b'["c%d"]={}' % index for index in range(1_000_000))
         + b"}}", "text/plain", lua.TOO_LARGE, 413),
        ("a table with more entries than the reader takes",
         b'HermesAddonDB = {["characters"] = {["c-1"] = {["list"] = {'
         + b",".join(b"1" for _ in range(150_000)) + b"}}}}", "text/plain",
         lua.TOO_LARGE, 413),
        ("HermesAddonDB that is not a table", b'HermesAddonDB = 42\n',
         "text/plain", lua.NOT_A_TABLE, 400),
        ("a positional list of characters",
         b'HermesAddonDB = {["characters"] = {{["character"] = {["name"] = "A"}}}}\n',
         "text/plain", lua.NOT_A_TABLE, 400),
        ("no characters key", b'HermesAddonDB = {["last"] = "Douglas-6796"}\n',
         "text/plain", lua.NO_CHARACTERS, 400),
        ("an empty body", b"", "text/plain", lua.UNPARSEABLE, 400),
        ("a form with no dump part",
         b'--B\r\nContent-Disposition: form-data; name="other"\r\n\r\nx'
         b'\r\n--B--\r\n', "multipart/form-data; boundary=B",
         lua.UNPARSEABLE, 400),
        ("a content type that is not an upload", b'HermesAddonDB = {}\n',
         "application/json", lua.UNPARSEABLE, 400),
    ]


def case_upload_refusals(ctx):
    """Every hostile fixture is a named page, never a traceback or a hang."""
    for label, body, content_type, code, expected_status in _hostile_fixtures(ctx):
        started = time.monotonic()
        status, text = _upload(ctx, body, content_type)
        seconds = time.monotonic() - started
        if status != expected_status:
            _fail("upload-refusals", f"{expected_status} for {label}",
                  f"{status} {text[:200]!r}")
        if f'data-refusal="{code}"' not in text:
            _fail("upload-refusals", f"{code} rendered for {label}", text[:600])
        if "Traceback" in text:
            _fail("upload-refusals", f"no traceback for {label}", text[:300])
        if seconds > 5.0:
            _fail("upload-refusals", f"{label} refused within 5s", f"{seconds:.1f}s")
    # Braces and tags inside a string are data: escaped, never markup.
    body = (b'HermesAddonDB = {["characters"] = {["A-1"] = {["character"] = '
            b'{["name"] = "<b>Dou{glas}</b>", ["level"] = 5}}}}\n')
    status, text = _upload(ctx, body)
    if status != 200 or "&lt;b&gt;Dou{glas}&lt;/b&gt;" not in text:
        _fail("upload-refusals", "a name is escaped, never markup", text[:600])


class _TrickleClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def case_upload_bounds(ctx):
    """Each cap trips on a fixture built to exceed it, by its own code."""
    lua = ctx.lua
    status, text = _upload(ctx, b"x" * (ctx.dump.MAX_UPLOAD_BYTES + 1))
    if status != 413 or f'data-refusal="{lua.TOO_LARGE}"' not in text:
        _fail("upload-bounds", "413 dump_too_large one byte over the body cap",
              f"{status} {text[:200]!r}")

    over = ctx.dump.MAX_CHARACTERS + 50
    body = (b'HermesAddonDB = {["characters"] = {'
            + b",".join(b'["c%d-1"]={}' % index for index in range(over)) + b"}}")
    status, text = _upload(ctx, body)
    if status != 422 or f'data-refusal="{lua.TOO_MANY_CHARACTERS}"' not in text:
        _fail("upload-bounds",
              f"422 dump_too_many_characters for {over} characters",
              f"{status} {text[:200]!r}")

    body = b"HermesAddonDB = " + b"{" * 10000 + b"}" * 10000 + b"\n"
    status, text = _upload(ctx, body)
    if status != 422 or f'data-refusal="{lua.TOO_DEEP}"' not in text:
        _fail("upload-bounds", "422 dump_too_deep for 10,000 levels",
              f"{status} {text[:200]!r}")

    # Wall clock, body side: a stream that never finishes is given up on.
    ticks = _TrickleClock()

    class Trickle:
        def read(self, size):
            ticks.now += 1.0
            return b"x"

    try:
        ctx.dump.read_limited(Trickle(), 1024, deadline=0.5, clock=ticks)
    except lua.Refusal as refusal:
        if refusal.code != lua.TOO_SLOW:
            _fail("upload-bounds", f"{lua.TOO_SLOW} for a body that never ends",
                  refusal.code)
    else:
        _fail("upload-bounds", "the body reader gives up on a trickle",
              "read_limited returned")

    # Wall clock, parse side, through the real request path.
    original = ctx.dump.LIMITS
    ctx.dump.LIMITS = lua.Limits(max_chars=original.max_chars,
                                 max_depth=original.max_depth,
                                 max_nodes=original.max_nodes,
                                 max_entries=original.max_entries,
                                 wall_seconds=-1.0)
    try:
        status, text = _upload(
            ctx, b'HermesAddonDB = {["a"] = {'
                 + b",".join(b"%d" % index for index in range(8000)) + b"}}")
    finally:
        ctx.dump.LIMITS = original
    if status != 408 or f'data-refusal="{lua.TOO_SLOW}"' not in text:
        _fail("upload-bounds", "408 dump_too_slow when reading overruns its clock",
              f"{status} {text[:200]!r}")


WRITE_CALLS = {"write", "write_text", "write_bytes", "mkdir", "unlink",
               "remove", "rmdir", "rename", "replace", "open"}
FILE_IMPORTS = {"tempfile", "shutil", "subprocess", "os", "sqlite3", "pathlib"}


def case_upload_no_writes(ctx):
    """The request path holds no write call, and no tree changes under it."""
    violations = []
    for name in ("dump.py", "lua.py"):
        path = Path(ctx.module_dir) / name
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id in WRITE_CALLS:
                    violations.append(f"{name}:{node.lineno}: {func.id}()")
                elif isinstance(func, ast.Attribute) and func.attr in WRITE_CALLS:
                    violations.append(f"{name}:{node.lineno}: .{func.attr}()")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in FILE_IMPORTS:
                        violations.append(f"{name}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                if (node.module or "").split(".")[0] in FILE_IMPORTS:
                    violations.append(f"{name}:{node.lineno}: from {node.module}")
    if violations:
        _fail("upload-no-writes",
              "dump.py and lua.py hold no write call and no file import",
              "; ".join(violations))

    with tempfile.TemporaryDirectory(prefix="chat-gates-nowrite-") as tmp:
        state = Path(tmp) / "state"
        shutil.copytree(ctx.character_fixture, state)
        watched = {
            "character fixture": state,
            "module": Path(ctx.module_dir),
            "wow-character": ROOT / "wow-character",
        }
        before = {name: _tree_digest(root) for name, root in watched.items()}
        body = ctx.dump_fixture.read_bytes()
        ctx.server.upload_response(body, "text/plain")
        ctx.server.upload_response(b'HermesAddonDB = {["characters"] = {}}\n')
        ctx.server.upload_response(b"x" * (ctx.dump.MAX_UPLOAD_BYTES + 1))
        ctx.server.respond("/upload", {}, ctx.read_db, ctx.read_db, state)
        ctx.server.respond("/upload", {}, ctx.read_db, ctx.read_db, state,
                           method="POST", body=body, content_type="text/plain")
        for name, root in watched.items():
            after = _tree_digest(root)
            if after != before[name]:
                added = sorted(set(after) - set(before[name]))
                changed = sorted(path for path in set(after) & set(before[name])
                                 if after[path] != before[name][path])
                removed = sorted(set(before[name]) - set(after))
                _fail("upload-no-writes", f"{name} is byte-identical after the requests",
                      f"added {added[:5]} changed {changed[:5]} removed {removed[:5]}")


def case_upload_no_exec(ctx):
    """A dump is data: no reader may reach for eval, an interpreter or lupa.

    The worker sandbox is the test. `wow-chat` starts a process only to dispatch
    a neighbour's documented CLI, never to interpret a dump: `server.py` runs the
    auction plan engine and `leveling.py` runs the `wow-leveling` CLIs the site
    is built for, both as argv and never through a shell. Every other file in the
    module starts none. The importer shells out only to fetch an armory page,
    never to read a dump, so it is held to the eval/exec/lupa rule and nothing
    wider.
    """
    forbidden_calls = {"eval", "exec", "compile", "__import__"}
    interpreter_needles = ("loadstring", "dofile", "import lupa", "from lupa")
    subprocess_callers = {"server.py", "leveling.py"}
    shell_needles = ("shell=True", "Popen(", "os.system", "os.popen")
    violations = []
    targets = [(path, True) for path in sorted(Path(ctx.module_dir).rglob("*.py"))]
    targets.append((IMPORTER, False))
    for path, is_site in targets:
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError as error:
            _fail("upload-no-exec", f"{path.name} parses", repr(error))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in forbidden_calls:
                violations.append(f"{path.name}:{node.lineno}: {node.func.id}()")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr in {"system", "popen"} \
                    and getattr(node.func.value, "id", "") == "os":
                violations.append(f"{path.name}:{node.lineno}: os.{node.func.attr}()")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = ([alias.name for alias in node.names]
                           if isinstance(node, ast.Import) else [node.module or ""])
                for module in modules:
                    root = module.split(".")[0]
                    if root == "lupa":
                        violations.append(f"{path.name}:{node.lineno}: imports lupa")
                    elif is_site and root == "subprocess" \
                            and path.name not in subprocess_callers:
                        violations.append(f"{path.name}:{node.lineno}: imports subprocess")
        if is_site and path.name in subprocess_callers:
            for needle in shell_needles:
                if needle in source:
                    violations.append(f"{path.name}: contains {needle!r}")
        for needle in interpreter_needles:
            if needle in source:
                violations.append(f"{path.name}: contains {needle!r}")
    if violations:
        _fail("upload-no-exec",
              "no eval/exec/interpreter in the readers, and no shell string in "
              "the one file that starts a process",
              "; ".join(violations))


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


# ------------------------------------------------------------------- plan

def _plan_response(ctx, path="/plan", query=None, auction=None, read_db=None):
    response = ctx.server.respond(path, query or plan_fixture.visitor_query(),
                                  read_db or ctx.read_db, read_db or ctx.read_db,
                                  auction=auction or ctx.auction)
    return response.status, response.body.decode("utf-8")


def case_plan_page(ctx):
    """A visitor's /plan renders the engine's own document, age and caveat included."""
    status, text = _plan_response(ctx)
    if status != 200:
        _fail("plan-page", "200 for a valid visitor", f"{status} {text[:600]}")
    for needle in ("Purse plan", "canary-player", "Troll", "Alchemy",
                   "Canary Potion", "Widget", "Hollow Gem",
                   "Recipe", "Crafts", "Book share",
                   "2 of 10 units (20%)", "8s 40c", "82s 75c", "74s 35c",
                   "885% on spend", "What the plan buys", "The recipes screened",
                   "One market, one book", "10 minutes old"):
        if needle not in text:
            _fail("plan-page", f"{needle!r} on the plan page", text[:1500])
    # The snapshot's age, not the request's: a page that dates the plan with the
    # clock would call a stale book current.
    if "20261203T000000Z" not in text:
        _fail("plan-page", "the snapshot's own retrieved_at", text[:1200])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("plan-page", f"no {leak!r} on the page", "the page leaked it")
    # Determinism: the same inputs render the same bytes.
    _, again = _plan_response(ctx)
    if again != text:
        _fail("plan-page", "a byte-identical second render", "the page changed")
    # The plan needs the auction cache, never either wow-chat database.
    missing = ctx.fixture / "no-such-read-model.db"
    status, trade = _plan_response(ctx, read_db=missing)
    if status != 200:
        _fail("plan-page", "200 with neither wow-chat database",
              f"{status} {trade[:300]}")
    if missing.exists():
        _fail("plan-page", "a missing database stays missing",
              "the plan route created it")
    # A form serialises checkbox professions as one comma-joined value. The
    # dispatch splits it into separate argv tokens: `--professions=A,B` would
    # reach the settings layer as a single name and refuse `unknown_profession`.
    status, two = _plan_response(ctx, query=plan_fixture.visitor_query(
        professions="Alchemy,Enchanting"))
    if status != 200 or "Canary Potion" not in two:
        _fail("plan-page", "200 for two comma-joined professions",
              f"{status} {two[:400]}")


def case_plan_golden(ctx):
    status, text = _plan_response(ctx)
    if status != 200:
        _fail("plan-golden", "200 for the golden plan", f"{status} {text[:300]}")
    golden_path = ctx.fixture / "golden" / PLAN_GOLDEN
    if not golden_path.is_file():
        _fail("plan-golden", f"a frozen page at {golden_path.name}", "missing")
    body = text.encode("utf-8")
    expected = golden_path.read_bytes()
    if body != expected:
        _fail("plan-golden",
              f"sha256 {sha256(expected)} ({len(expected)} bytes)",
              f"sha256 {sha256(body)} ({len(body)} bytes)", _artifact(body))


def _plan_refusal_cases():
    """(label, query, expected code, auction) — one case per named refusal."""
    seconds = plan_fixture.visitor_query
    return [
        ("a request with no character", seconds(character=None),
         "settings_incomplete", None),
        ("a display name where a slug belongs",
         seconds(character="Not A Slug"), "bad_character", None),
        ("a profession outside the vocabulary",
         seconds(professions="Basketweaving"), "unknown_profession", None),
        ("a race this world does not have",
         seconds(race="Pandaren"), "unknown_race", None),
        ("a race and a faction that disagree",
         seconds(race="Human", faction="Horde"), "faction_race_conflict", None),
        ("a race that cannot shop this house",
         seconds(race="Human"), "market_mismatch", None),
        ("a character the snapshot never cached",
         seconds(character="nobody-here"), "no_player_snapshot", None),
        ("a realm the snapshot was not written for",
         seconds(realm="Elsewhere"), "unknown_realm", None),
        ("a budget that is not a number of gold",
         seconds(budget_g="lots"), "settings_shape", None),
        ("a profession name that looks like an option",
         seconds(professions="--scope"), "settings_shape", None),
        ("a snapshot past the freshness bound", seconds(), "stale_snapshot", "stale"),
        ("an auction cache that was never written", seconds(),
         "missing_snapshot", "missing"),
    ]


def case_plan_refusals(ctx):
    """Every refusal is a page naming the engine's code, never a stack trace."""
    for label, query, code, auction in _plan_refusal_cases():
        if auction == "stale":
            auction = plan_fixture.build(ctx.server, now=plan_fixture.STALE_NOW)
        elif auction == "missing":
            auction = plan_fixture.build(ctx.server, cache=False)
        status, text = _plan_response(ctx, query=query, auction=auction)
        if status != 409:
            _fail("plan-refusals", f"409 for {label}", f"{status} {text[:400]}")
        if f'data-refusal="{code}"' not in text:
            _fail("plan-refusals", f"{code} rendered for {label}", text[:700])
        if f"Refused: {code}" not in text:
            _fail("plan-refusals", f"{code} named in the page text for {label}",
                  text[:700])
        if "Traceback" in text:
            _fail("plan-refusals", f"no traceback for {label}", "a traceback reached the page")
        if "<table" in text:
            _fail("plan-refusals", f"no plan table for {label}",
                  "a refused request rendered a plan")


def case_plan_report(ctx):
    """`/plan?report=1` draws the report, whose age is the report's own `as_of`."""
    query = plan_fixture.visitor_query(report="1")
    status, text = _plan_response(ctx, query=query)
    if status != 200:
        _fail("plan-report", "200 for a valid visitor", f"{status} {text[:600]}")
    for needle in ("Plan report", "Verdict", "There is a plan: 2 crafts",
                   "Headline numbers", "885% on spend", "10 minutes old",
                   "One market, one book"):
        if needle not in text:
            _fail("plan-report", f"{needle!r} on the report page", text[:1200])
    # The age comes from `as_of`, not from the plan's snapshot block: tamper
    # with as_of alone and the page must follow it.
    document = plan_fixture.document(ctx.server, ctx.auction,
                                     ctx.server.REPORT_SCRIPT)
    if document.get("schema") != ctx.server.REPORT_SCHEMA:
        _fail("plan-report", "a wow-auction-report/1 document",
              f"{document.get('schema')!r}")
    document["as_of"]["retrieved_at"] = "20260101T000000Z"
    page = ctx.html.render(ctx.view.blocks(ctx.server.REPORT_SCHEMA, document))
    if "20260101T000000Z" not in page:
        _fail("plan-report", "the page dates the report from as_of",
              page[:1200])
    if "20261203T000000Z" in page:
        _fail("plan-report", "as_of wins over the plan's snapshot block",
              "the page read the snapshot, not as_of")


def case_plan_crash(ctx):
    """A planner that dies is a 503 page; its traceback stays in the log."""
    with tempfile.TemporaryDirectory(prefix="chat-gates-crash-") as tmp:
        scripts = Path(tmp)
        for name in (ctx.server.PLAN_SCRIPT, ctx.server.REPORT_SCRIPT):
            (scripts / name).write_text("raise RuntimeError('planner-boom')\n",
                                        encoding="utf-8", newline="")
        auction = ctx.auction._replace(scripts=scripts)
        status, text = _plan_response(ctx, auction=auction)
        report_status, report_text = _plan_response(
            ctx, query=plan_fixture.visitor_query(report="1"), auction=auction)
    for label, code, page in (("plan", status, text), ("report", report_status, report_text)):
        if code != 503:
            _fail("plan-crash", f"503 when the planner dies ({label})",
                  f"{code} {page[:400]}")
        for leak in ("Traceback", "RuntimeError", "planner-boom"):
            if leak in page:
                _fail("plan-crash",
                      f"no {leak!r} from the engine's stderr on the {label} page",
                      page[:600])
        if "could not answer" not in page:
            _fail("plan-crash", f"a page that says the engine could not answer ({label})",
                  page[:600])


def case_plan_readonly(ctx):
    """A request writes nothing, and the dispatch is a list, never a shell line."""
    argv, refusal = ctx.server.auction_argv(plan_fixture.visitor_query(), ctx.auction)
    if refusal is not None:
        _fail("plan-readonly", "an argv for a valid visitor", repr(refusal))
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        _fail("plan-readonly", "argv as a list of strings", repr(argv))
    command = ctx.server.auction_command(ctx.server.PLAN_SCRIPT, argv, ctx.auction)
    if not isinstance(command, list):
        _fail("plan-readonly", "the command is a list, never a shell string",
              type(command).__name__)
    if "--out" not in command:
        _fail("plan-readonly", "the engine is told where to write", command)
    if command[command.index("--out") + 1] != os.devnull:
        _fail("plan-readonly",
              f"--out spent on {os.devnull}, so a request writes no file",
              command[command.index("--out") + 1])
    root = Path((ctx.auction.env or {}).get("NOTTHOTT_HOME") or ctx.fixture)
    before = _tree_digest(root)
    _plan_response(ctx)
    _plan_response(ctx, query=plan_fixture.visitor_query(report="1"))
    after = _tree_digest(root)
    if before != after:
        changed = sorted(set(before) ^ set(after)) or [
            name for name in before if before[name] != after.get(name)]
        _fail("plan-readonly", "the data root unchanged across requests",
              f"changed: {changed[:4]}")
    for path in (ctx.read_db, ctx.search.default_paths()[0]):
        if not Path(path).is_file():
            continue
        conn = ctx.search.connect(path)
        try:
            mode = conn.execute("PRAGMA query_only").fetchone()[0]
        finally:
            conn.close()
        if mode != 1:
            _fail("plan-readonly", f"PRAGMA query_only on {Path(path).name}",
                  f"query_only={mode}")


# ------------------------------------------------- auction screens beyond the plan

# A dislocation (five listings, one at 100c against a 5000g median) and a vendor
# item (a 6000g book against a 10s vendor price): the two screens need rows that
# clear their floors, and the pinned snapshot has none.
SCREEN_LISTINGS = [
    [6, 100, 1, "h"], [6, 500000, 10, "h"], [6, 500000, 10, "h"],
    [6, 500000, 10, "h"], [6, 500000, 10, "h"],
    [8, 600000, 4, "h"],
]
SCREEN_VENDOR = {
    "schema": "wow-auction-vendor-prices/1",
    "source": "a canary vendor price file",
    "observed_at": "2026-12-03T00:00:00Z",
    "items": {"5": 30, "8": 1000},
}


def _screen_auction(ctx):
    """The canary market plus the two planted rows, built once per case."""
    return plan_fixture.build(ctx.server, listings=SCREEN_LISTINGS,
                              vendor=SCREEN_VENDOR)


def _screen_response(ctx, path, query=None, auction=None, read_db=None):
    response = ctx.server.respond(path, query or {}, read_db or ctx.read_db,
                                  read_db or ctx.read_db,
                                  auction=auction or _screen_auction(ctx))
    return response.status, response.body.decode("utf-8")


def case_flips_page(ctx):
    """/flips draws the screen's own document: margins, caps and the age."""
    status, text = _screen_response(ctx, "/flips", plan_fixture.visitor_query())
    if status != 200:
        _fail("flips-page", "200 for a valid visitor", f"{status} {text[:600]}")
    for needle in ("Per-craft margins", "canary-player", "Troll", "Alchemy",
                   "Canary Potion", "Widget", "Crafts by purse",
                   "Crafts by reagents", "Units listed", "learn needed",
                   "10 minutes old", "20261203T000000Z", "Screened —",
                   "stress-canary-build", "What a margin is",
                   "One market, one book"):
        if needle not in text:
            _fail("flips-page", f"{needle!r} on the margins page", text[:1800])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("flips-page", f"no {leak!r} on the page", "the page leaked it")
    _, again = _screen_response(ctx, "/flips", plan_fixture.visitor_query())
    if again != text:
        _fail("flips-page", "a byte-identical second render", "the page changed")
    # The screen reads the auction cache, never either wow-chat database.
    missing = ctx.fixture / "no-such-read-model.db"
    status, trade = _screen_response(ctx, "/flips", plan_fixture.visitor_query(),
                                     read_db=missing)
    if status != 200:
        _fail("flips-page", "200 with neither wow-chat database",
              f"{status} {trade[:300]}")
    if missing.exists():
        _fail("flips-page", "a missing database stays missing",
              "the margins route created it")


def case_flips_refusals(ctx):
    """A refusal is the engine's code on a 409, never an unpriced table."""
    cases = (
        ("no character", plan_fixture.visitor_query(character=None),
         "settings_incomplete"),
        ("a profession outside the vocabulary",
         plan_fixture.visitor_query(professions="Basketweaving"),
         "unknown_profession"),
        ("a budget that is not a number of gold",
         plan_fixture.visitor_query(budget_g="lots"), "settings_shape"),
    )
    for label, query, code in cases:
        status, text = _screen_response(ctx, "/flips", query)
        if status != 409:
            _fail("flips-refusals", f"409 for {label}", f"{status} {text[:400]}")
        if f'data-refusal="{code}"' not in text:
            _fail("flips-refusals", f"{code} rendered for {label}", text[:800])
        if "<table" in text:
            _fail("flips-refusals", f"no priced table for {label}",
                  "a refused request rendered margins")


def case_flip_scan_page(ctx):
    """/flip-scan draws the ranked matches and the floor that produced them."""
    status, text = _screen_response(ctx, "/flip-scan")
    if status != 200:
        _fail("flip-scan-page", "200 for the canary book", f"{status} {text[:600]}")
    for needle in ("Flip scan", "Underpriced listings (1)", "Flask",
                   "at least 5 live listings", "60% of the median",
                   "1g left after the", "10 minutes old",
                   "20261203T000000Z", "0.00x", "46g 48s 99c",
                   "One market, one book"):
        if needle not in text:
            _fail("flip-scan-page", f"{needle!r} on the scan page", text[:1800])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("flip-scan-page", f"no {leak!r} on the page", "the page leaked it")
    # An honest empty screen: the pinned snapshot has no dislocation, and the
    # page says the filter found nothing rather than claiming none exists.
    status, empty = _screen_response(ctx, "/flip-scan", auction=ctx.auction)
    if status != 200:
        _fail("flip-scan-page", "200 for a book with no match", f"{status} {empty[:400]}")
    if "No item clears that floor" not in empty:
        _fail("flip-scan-page", "an empty screen says so", empty[:1200])
    missing = ctx.fixture / "no-such-read-model.db"
    status, trade = _screen_response(ctx, "/flip-scan", read_db=missing)
    if status != 200:
        _fail("flip-scan-page", "200 with neither wow-chat database",
              f"{status} {trade[:300]}")


def case_vendor_watch_page(ctx):
    """/vendor-watch draws the flips, the vendor source and its own age."""
    status, text = _screen_response(ctx, "/vendor-watch")
    if status != 200:
        _fail("vendor-watch-page", "200 for the canary market",
              f"{status} {text[:600]}")
    for needle in ("Vendor watch", "Canary Widget", "10s",
                   "55g 70s", "600x", "Canary Vendor", "Canary Vale",
                   "Vendor prices: a canary vendor price file, observed "
                   "2026-12-03T00:00:00Z (10m old)",
                   "25 minutes", "10 minutes old", "One market, one book"):
        if needle not in text:
            _fail("vendor-watch-page", f"{needle!r} on the vendor page",
                  text[:1800])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("vendor-watch-page", f"no {leak!r} on the page",
                  "the page leaked it")
    # A book with no vendor flip is a notice, not an invented row.
    status, empty = _screen_response(ctx, "/vendor-watch", auction=ctx.auction)
    if status != 200:
        _fail("vendor-watch-page", "200 for a book with no flip",
              f"{status} {empty[:400]}")
    if "No vendor item clears that floor" not in empty:
        _fail("vendor-watch-page", "an empty watch says so", empty[:1200])
    # The page never ages vendor prices with the clock: a file that dates
    # nothing is a named refusal, not a number aged at request time.
    undated = {"schema": "wow-auction-vendor-prices/1", "items": {"8": 1000}}
    status, refused = _screen_response(
        ctx, "/vendor-watch",
        auction=plan_fixture.build(ctx.server, listings=SCREEN_LISTINGS,
                                   vendor=undated))
    if status != 409 or 'data-refusal="vendor_undated"' not in refused:
        _fail("vendor-watch-page", "409 vendor_undated for an undated file",
              f"{status} {refused[:600]}")


def case_screens_readonly(ctx):
    """Each screen's machine mode writes no file and the dispatch is a list."""
    auction = _screen_auction(ctx)
    for script in (ctx.server.FLIPS_SCRIPT, ctx.server.FLIP_SCAN_SCRIPT,
                   ctx.server.VENDOR_SCRIPT):
        command = ctx.server.auction_command(script, [], auction, out=False)
        if not isinstance(command, list) or not all(isinstance(p, str)
                                                    for p in command):
            _fail("screens-readonly", "argv as a list of strings", repr(command))
        if "--json" not in command:
            _fail("screens-readonly", f"{script} dispatched in its document mode",
                  command)
        if "--out" in command:
            _fail("screens-readonly",
                  f"no --out for {script}: its machine mode writes no file",
                  command)
    root = Path((auction.env or {}).get("NOTTHOTT_HOME") or ctx.fixture)
    before = _tree_digest(root)
    _screen_response(ctx, "/flips", plan_fixture.visitor_query(), auction)
    _screen_response(ctx, "/flip-scan", auction=auction)
    _screen_response(ctx, "/vendor-watch", auction=auction)
    after = _tree_digest(root)
    if before != after:
        changed = sorted(set(before) ^ set(after)) or [
            name for name in before if before[name] != after.get(name)]
        _fail("screens-readonly", "the data root unchanged across requests",
              f"changed: {changed[:4]}")


def case_quest_detail(ctx):
    """A quest page states objectives, rewards, requirements and the chain,
    and names the fee it cannot know instead of inventing one."""
    status, _, body, _ = ctx.server.respond(f"/quest/{GOLDEN_ITEM}", {},
                                            ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("quest-detail", "200 for the fixture quest",
              f"{status} {text[:300]}")
    for needle in ("The Ardent Errand", "Objectives (2)", "Ardent Custodian",
                   "Tough Jerky", "Rewards (1)", "Wicked Chain Bracers",
                   "Repeatable", "Requirements (2)",
                   "+250 reputation with Ratchet", "Chain",
                   "Rise, Thunderfury!"):
        if needle not in text:
            _fail("quest-detail", f"{needle!r} on the page", text[:1200])
    if 'href="/item/868"' not in text:
        _fail("quest-detail", "an item link on the objective",
              "no /item/868 href")
    if text.find("Ardent Custodian") > text.find("Tough Jerky"):
        _fail("quest-detail", "objectives in stored order",
              "the fixture order was not kept")
    if "turn-in fee in money is not recorded" not in text:
        _fail("quest-detail", "the money absence is named", text[-900:])
    missing, _, missing_body, _ = ctx.server.respond("/quest/999999", {},
                                                     ctx.read_db, ctx.read_db)
    if missing != 404 or b"No quest" not in missing_body:
        _fail("quest-detail", "404 'No quest' for an unknown id",
              f"{missing} {missing_body[:160]!r}")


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
        "quest-page": ctx.quest.answer(ctx.read_db, GOLDEN_ITEM),
        "character-page": ctx.character.load("ada-lovelace",
                                           ctx.character_fixture),
        "leveling-plan": {"level": 48, "faction": "Alliance", "character": None,
                          "route": {"status": "refused",
                                    "refused": "quest_state_required", "detail": ""},
                          "quests": {"status": "refused",
                                     "refused": "quest_state_required", "detail": ""},
                          "refusals": [{"code": "quest_state_required",
                                        "text": "no quest log", "detail": ""}],
                          "counts": {}, "built_at": ""},
        "quest-endpoints": {"ids": [3371], "endpoints": [], "unresolved": [],
                            "refusals": [{"code": "ids_required",
                                          "text": "no ids", "detail": ""}],
                            "counts": {}, "built_at": ""},
        "wow-auction-plan/1": plan_fixture.document(ctx.server, ctx.auction),
        "wow-auction-report/1": plan_fixture.document(
            ctx.server, ctx.auction, ctx.server.REPORT_SCRIPT),
        "not-found": {"what": "item", "id": 999999, "counts": counts,
                      "built_at": ""},
        "unavailable": {"notice": "gone", "counts": {}, "built_at": ""},
    }
    # The refusal shape shares the plan schema, so it is rendered here too: a
    # document with ok=False must still be a page, not an exception. This is the
    # engine's own refusal, produced by dispatching a request it will not take.
    documents["wow-auction-plan/1 (refused)"] = plan_fixture.document(
        ctx.server, ctx.auction,
        query=plan_fixture.visitor_query(character="Not A Slug"))
    for schema, document in documents.items():
        try:
            blocks = ctx.view.blocks(schema.split(" ")[0], document)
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
            ("/quest/868", 200, b"Objectives"),
            ("/quest/999999", 404, b"No quest"),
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


def _vendored_modules(ctx):
    """The import names the vendoring manifest allows. Nothing installed."""
    manifest_path = ctx.module_dir.parent / "vendor" / "MANIFEST.json"
    if not manifest_path.is_file():
        return set()
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    names = set()
    for entry in manifest.get("entries") or []:
        module = str(entry.get("python_module") or "").strip()
        if module:
            names.add(module.split(".")[0])
    return names


def case_imports(ctx):
    allowed = set(sys.stdlib_module_names) | LOCAL_MODULES | _vendored_modules(ctx)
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
        _fail("imports", "stdlib, local modules and the vendored manifest only",
              "; ".join(violations))


# ---------------------------------------------------------------- leveling

@contextmanager
def _env(**values):
    """Set env for one request; the leveling CLIs inherit the process env."""
    saved = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _leveling_page(ctx, query=None, **env):
    with _env(**env):
        status, _, body, _ = ctx.server.respond("/plan/leveling", query or {},
                                                ctx.read_db, ctx.read_db)
    return status, body.decode("utf-8")


def _turnins_page(ctx, query=None, **env):
    with _env(**env):
        status, _, body, _ = ctx.server.respond("/plan/turnins", query or {},
                                                ctx.read_db, ctx.read_db)
    return status, body.decode("utf-8")


def case_leveling_route(ctx):
    """A level alone reaches the route; the quest half refuses by name."""
    status, text = _leveling_page(ctx, {"level": ["48"]}, NOTTHOTT_HOME=GPS_CANARY)
    if status != 200:
        _fail("leveling-route", "200 for a level-only plan", f"{status} {text[:300]}")
    for needle in ("Leveling plan", "99-canary", "135,100", "2,054,900",
                   'data-refusal="quest_state_required"'):
        if needle not in text:
            _fail("leveling-route", f"{needle!r} on the level-only page", text[:600])
    # The fixture host holds a dump-backed character named `canary`. A level-only
    # request must not read it: that would answer a stranger with the operator's
    # quest log. Its open quests are the proof the log was not consulted.
    if "900001" in text or "Canary Seeds" in text:
        _fail("leveling-route",
              "no other character's quest log on a level-only request",
              "the fixture character's open quests reached the page")
    if "Traceback" in text:
        _fail("leveling-route", "no traceback", text[:400])


def case_leveling_quests(ctx):
    """A supplied character turns the open-quest list on, from its own file."""
    status, text = _leveling_page(
        ctx, {"level": ["48"], "character": ["canary"]}, NOTTHOTT_HOME=GPS_CANARY)
    if status != 200:
        _fail("leveling-quests", "200 for a plan with a quest log",
              f"{status} {text[:300]}")
    for needle in ("Canary Seeds", "Canary Watch", "900001", "900002",
                   "1 of 3 quests done"):
        if needle not in text:
            _fail("leveling-quests", f"{needle!r} in the open-quest list", text[:600])
    if 'data-refusal="quest_state_required"' in text:
        _fail("leveling-quests", "no state refusal when a character is supplied",
              text[:400])
    # 900003 is the one completed quest; it is done, so it is not open work.
    if "Canary Proof" in text:
        _fail("leveling-quests", "completed work is not listed as open",
              "the completed quest reached the open list")


def case_leveling_refusals(ctx):
    """Every refusal is a named code on a page, never a traceback."""
    cases = [
        ({}, {}, 400, "level_required"),
        ({"level": ["abc"]}, {}, 400, "level_invalid"),
        ({"level": ["0"]}, {}, 400, "level_invalid"),
        ({"level": ["61"]}, {}, 400, "level_invalid"),
        ({"level": ["48"], "faction": ["Neutral"]}, {}, 400, "faction_invalid"),
        ({"level": ["48"], "character": ["../etc"]}, {}, 400, "character_invalid"),
        ({"level": ["48"], "faction": ["Horde"]},
         {"NOTTHOTT_HOME": GPS_CANARY}, 200, "route_faction_unsupported"),
        ({"level": ["48"], "character": ["ghost"]},
         {"NOTTHOTT_HOME": GPS_CANARY}, 200, "no_state_folder"),
    ]
    with tempfile.TemporaryDirectory(prefix="chat-gate-nohome-") as tmp:
        cases.append(({"level": ["48"]}, {"NOTTHOTT_HOME": tmp}, 200, "no_route_levels"))
        for query, env, want_status, code in cases:
            status, text = _leveling_page(ctx, query, **env)
            needle = f'data-refusal="{code}"'
            if status != want_status or needle not in text:
                _fail("leveling-refusals",
                      f"{want_status} and {needle} for {query}",
                      f"{status}; codes on the page: "
                      f"{[part.split(chr(34))[1] for part in text.split('data-refusal=')[1:]]}"
                      f" {text[:200]}")
            if "Traceback" in text:
                _fail("leveling-refusals", f"no traceback for {query}", text[:400])


def case_leveling_turnins(ctx):
    """Turn-ins render from end-NPC spawns; bad input is a named refusal."""
    status, text = _turnins_page(
        ctx, {"ids": ["3371,4726"]},
        NOTTHOTT_HOME=GPS_CANARY, WOW_FOREVER_POLESTAR_DATA=QUEST_PACK_CANARY)
    if status != 200:
        _fail("leveling-turnins", "200 for a turn-in lookup", f"{status} {text[:300]}")
    for needle in ("Dwarven Justice", "Broodling Essence", "Curator Thorius",
                   "Dying Archaeologist", "Searing Gorge", "41.14, 25.56"):
        if needle not in text:
            _fail("leveling-turnins", f"{needle!r} on the turn-in page", text[:600])
    if "data-refusal=" in text:
        _fail("leveling-turnins", "no refusal when the pack answers", text[:400])

    for query, want_status, code in (
        ({}, 400, "ids_required"),
        ({"ids": ["abc"]}, 400, "ids_invalid"),
        ({"ids": ["0"]}, 400, "ids_invalid"),
        ({"ids": [",".join(str(value) for value in range(1, 27))]}, 400, "ids_too_many"),
    ):
        status, text = _turnins_page(ctx, query,
                                    WOW_FOREVER_POLESTAR_DATA=QUEST_PACK_CANARY)
        if status != want_status or f'data-refusal="{code}"' not in text:
            _fail("leveling-turnins", f"{want_status} and {code} for {query}",
                  f"{status} {text[:300]}")

    # A pack with quests.json but no npcs.json is the checkout's real failure
    # mode: the tool exits 1 with a message on stderr. It must be a page.
    with tempfile.TemporaryDirectory(prefix="chat-gate-partial-pack-") as tmp:
        pack = Path(tmp) / "wow-sync/databases/polestar/data/forever"
        pack.mkdir(parents=True)
        (pack / "quests.json").write_text("{}", encoding="utf-8")
        status, text = _turnins_page(ctx, {"ids": ["3371"]},
                                    NOTTHOTT_HOME=tmp,
                                    WOW_FOREVER_POLESTAR_DATA=None)
        if status != 200 or 'data-refusal="quest_pack_unavailable"' not in text:
            _fail("leveling-turnins", "200 and quest_pack_unavailable for a "
                                      "pack with no npcs.json",
                  f"{status} {text[:400]}")
        if "Traceback" in text:
            _fail("leveling-turnins", "no traceback for a partial pack", text[:400])


DRAFTED_CANARY = ROOT / "testing" / "fixtures" / "drafted-guide"


def _drafted_page(ctx, slug="canary-drafted", home=None, **env):
    with _env(NOTTHOTT_HOME=home if home is not None else DRAFTED_CANARY, **env):
        status, _, body, _ = ctx.server.respond(f"/plan/guide/{slug}", {},
                                                ctx.read_db, ctx.read_db)
    return status, body.decode("utf-8")


def _drafted_home(tmp, *, polestar=True, folder=False, source=DRAFTED_CANARY):
    """A blank NOTTHOTT_HOME with the pieces a drafted route checks for."""
    home = Path(tmp)
    if polestar:
        (home / "wow-leveling/router/polestar/polestar").mkdir(parents=True)
    if folder:
        target = home / "wow-leveling/out/canary-drafted"
        shutil.copytree(Path(source) / "wow-leveling/out/canary-drafted", target)
    return home


def _refusal_code(text):
    return [part.split(chr(34))[1] for part in text.split("data-refusal=")[1:]]


def case_leveling_drafted(ctx):
    """The drafted folder is served read-only; every missing piece is named."""
    before = _tree_digest(DRAFTED_CANARY)
    status, text = _drafted_page(ctx)
    after = _tree_digest(DRAFTED_CANARY)
    if status != 200:
        _fail("leveling-drafted", "200 for a drafted guide",
              f"{status} {text[:300]}")
    for needle in ("Drafted leveling guide", "canary-drafted", "level 48 Human Mage",
                   "Canary Zone", "Second Canary Zone", "accept 900011",
                   "turnin 900013", "guide canary-drafted/00-canary-zone",
                   "5 quests in 9 steps", "2 completed id(s), 2 known",
                   "1 fail(s) across 2 guide(s)", "00-canary-zone.guide:57",
                   "state carries 1 unresolved id"):
        if needle not in text:
            _fail("leveling-drafted", f"{needle!r} on the drafted page", text[:600])
    # plan.md and evidence.guide_files both carry the operator's absolute paths;
    # neither may reach the page. The paths are read from the fixture at run
    # time, so this file holds no home path of its own.
    evidence = json.loads(
        (DRAFTED_CANARY / "wow-leveling/out/canary-drafted/evidence.json")
        .read_text(encoding="utf-8"))
    for leaked in evidence.get("guide_files") or []:
        if leaked in text:
            _fail("leveling-drafted", "no host path on the page",
                  f"the evidence path {leaked!r} reached the visitor")
    if "no model in the loop" in text:
        _fail("leveling-drafted", "plan.md is not served",
              "a sentence from plan.md reached the page")
    if "Traceback" in text:
        _fail("leveling-drafted", "no traceback", text[:400])
    if before != after:
        _fail("leveling-drafted", "the request writes nothing",
              f"the fixture tree changed: {sorted(set(after) - set(before))}")

    # A host that already holds the draft serves it with no Node at all: the
    # dependency gate belongs to drafting, not to reading.
    with tempfile.TemporaryDirectory(prefix="chat-gate-drafted-") as tmp:
        home = _drafted_home(tmp, polestar=False, folder=True)
        status, text = _drafted_page(ctx, home=home, PATH="")
        if status != 200 or "accept 900011" not in text:
            _fail("leveling-drafted", "a drafted folder serves on a host with "
                                      "no Node and no polestar checkout",
                  f"{status} {text[:300]}")
        if "data-refusal=" in text:
            _fail("leveling-drafted", "no refusal when the folder is present",
                  text[:300])

    # Each missing piece refuses by the code that names it, in the order the
    # drafting path needs them: node, then the checkout, then a draft run.
    scenarios = [
        ("node_missing", dict(polestar=True, folder=False), {"PATH": ""}),
        ("polestar_missing", dict(polestar=False, folder=False), {}),
        ("guide_not_drafted", dict(polestar=True, folder=False), {}),
    ]
    for code, pieces, env in scenarios:
        with tempfile.TemporaryDirectory(prefix=f"chat-gate-{code}-") as tmp:
            home = _drafted_home(tmp, **pieces)
            status, text = _drafted_page(ctx, home=home, **env)
            if status != 200 or _refusal_code(text) != [code]:
                _fail("leveling-drafted", f"200 and exactly {code}",
                      f"{status} {_refusal_code(text)} {text[:300]}")
            if "Traceback" in text:
                _fail("leveling-drafted", f"no traceback for {code}", text[:400])

    # A folder whose own validation failed, and one with no evidence at all.
    with tempfile.TemporaryDirectory(prefix="chat-gate-failed-") as tmp:
        home = _drafted_home(tmp, folder=True)
        evidence = (home / "wow-leveling/out/canary-drafted/evidence.json")
        document = json.loads(evidence.read_text(encoding="utf-8"))
        document["ok"] = False
        document["error"] = "unknown_quest_ids_in_guide"
        evidence.write_text(json.dumps(document), encoding="utf-8", newline="")
        status, text = _drafted_page(ctx, home=home)
        if status != 200 or _refusal_code(text) != ["guide_failed"]:
            _fail("leveling-drafted", "guide_failed for a failed draft",
                  f"{status} {_refusal_code(text)}")
        evidence.unlink()
        status, text = _drafted_page(ctx, home=home)
        if status != 200 or _refusal_code(text) != ["guide_unreadable"]:
            _fail("leveling-drafted", "guide_unreadable for no evidence.json",
                  f"{status} {_refusal_code(text)}")

    status, text = _drafted_page(ctx, slug="Not A Slug")
    if status != 400 or _refusal_code(text) != ["character_invalid"]:
        _fail("leveling-drafted", "400 and character_invalid for a bad slug",
              f"{status} {_refusal_code(text)}")

    # A real slug with no folder answers `guide_not_drafted` only on a host that
    # could draft: against the gate's own root there is no polestar checkout, so
    # the honest answer is `polestar_missing`. Give it the same fixture the
    # scenario above uses, or the case asserts the wrong code.
    with tempfile.TemporaryDirectory(prefix="chat-gate-ghost-") as tmp:
        home = _drafted_home(tmp, polestar=True, folder=False)
        status, text = _drafted_page(ctx, slug="ghost", home=home)
        if status != 200 or _refusal_code(text) != ["guide_not_drafted"]:
            _fail("leveling-drafted", "200 and guide_not_drafted for 'ghost'",
                  f"{status} {_refusal_code(text)}")


def case_leveling_golden(ctx):
    """The frozen leveling page, byte for byte."""
    status, text = _leveling_page(
        ctx, {"level": ["48"], "character": ["canary"], "faction": ["Alliance"]},
        NOTTHOTT_HOME=GPS_CANARY)
    if status != 200:
        _fail("leveling-golden", "200 for the golden leveling page",
              f"{status} {text[:300]}")
    golden = ctx.fixture / "golden" / GOLDEN_LEVELING
    if not golden.is_file():
        _fail("leveling-golden", f"a golden at {golden}", "missing")
    want = golden.read_bytes()
    got = text.encode("utf-8")
    if got != want:
        _fail("leveling-golden", f"byte-identical to {golden.name}",
              f"sha256 {sha256(got)} != {sha256(want)}",
              artifact=_artifact(got))


# ---------------------------------------------------------------- doc contract

# One entry per canary self_test plants, in the order it plants them. The count
# it prints and the doc contract below both read this tuple, and self_test fails
# if the executed canaries differ. A new canary therefore has to be named here,
# which is what turns a doc that still quotes the old number red.
CANARY_LABELS = (
    "search-join canary",
    "item-golden canary",
    "view-completeness canary",
    "block-renderer canary",
    "source-order canary",
    "unlisted-kind canary",
    "armory-caveat canary",
    "no-eval canary",
    "no-write canary",
    "depth-bound canary",
    "character-bound canary",
    "reputation-file canary",
    "leveling-refusal canary",
    "quest-id bound canary",
    "drafted-host-gate canary",
    "drafted-path-sanitiser canary",
    "doc-canary-count canary",
)

# The docs that document these two gates. CHANGELOG.md is deliberately out of
# scope: an entry records what shipped at a version, so its numbers are history
# and must not be rewritten — addon_release also plants a different count for
# its own self-test. The wow-chat docs currently quote no chat count (#52
# dropped it), so the chat half of this case is dormant until a number returns;
# the capability lines still quote one, and the self-test's own canary proves
# this case fails when a quoted number goes stale.
DOC_CANARY_FILES = ("README.md", "MODULE.md", "AGENTS.md")
DOC_CANARY_TOOLS = {
    "testing/chat_gates.py": "chat_gates",
    "testing/capability_gate.py": "capability_gate",
}
NUMBER_WORDS: dict[str, int] = dict(zip(
    ("one two three four five six seven eight nine ten eleven twelve thirteen "
     "fourteen fifteen sixteen seventeen eighteen nineteen twenty").split(),
    range(1, 21)))
_NUM = "|".join(NUMBER_WORDS) + r"|\d+"
QUOTED_BEFORE = re.compile(rf"\b({_NUM})\s+planted\s+defects?\b", re.IGNORECASE)
QUOTED_AFTER = re.compile(rf"\bplants?\s+({_NUM})\s+defects?\b", re.IGNORECASE)


def _quoted_count(line):
    """The canary count a doc line quotes, or None when it quotes no number."""
    for pattern in (QUOTED_BEFORE, QUOTED_AFTER):
        match = pattern.search(line)
        if not match:
            continue
        token = match.group(1).lower()
        return int(token) if token.isdigit() else int(NUMBER_WORDS[token])
    return None


def _capability_canary_count():
    """What capability_gate.py --self-test plants, from its own declared list."""
    testing_dir = str(ROOT / "testing")
    sys.path.insert(0, testing_dir)
    try:
        import capability_gate  # noqa: E402
    finally:
        sys.path.remove(testing_dir)
    return len(capability_gate.CANARY_LABELS)


def _display(path):
    """Repo-relative path for a failure message, absolute only outside the repo."""
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return str(path)


def case_doc_canary_count(ctx):
    """The docs for these two gates quote the count their tool plants today.

    Scope is the docs that document these gates: the module's README, MODULE
    and AGENTS, plus capability_gate.py's own docstring. A line with no number
    passes, so the wording may drop the count. A line that quotes a number but
    names no tool belongs to the tool named most recently in that file, else to
    the module's own tool, so splitting the count onto its own line does not
    hide it.
    """
    counts = {"chat_gates": len(CANARY_LABELS),
              "capability_gate": _capability_canary_count()}
    paths = [ctx.module_dir / name for name in DOC_CANARY_FILES]
    paths.append(ROOT / "testing" / "capability_gate.py")
    violations = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            violations.append(f"{_display(path)}: {error}")
            continue
        file_tool = ("capability_gate" if path.name == "capability_gate.py"
                     else "chat_gates")
        named_earlier = None
        for lineno, line in enumerate(text.splitlines(), 1):
            named = next((name for marker, name in DOC_CANARY_TOOLS.items()
                          if marker in line), None)
            if named is not None:
                named_earlier = named
            quoted = _quoted_count(line)
            if quoted is None:
                continue
            tool = named or named_earlier or file_tool
            if quoted != counts[tool]:
                violations.append(f"{_display(path)}:{lineno}: quotes {quoted} "
                                  f"planted defects, {tool} --self-test plants "
                                  f"{counts[tool]}")
    if violations:
        _fail("doc-canary-count", "every quoted self-test count matches its tool",
              "; ".join(violations))



CASES = (
    ("search-join", case_search_join),
    ("search-trap", case_search_trap),
    ("search-nameless", case_search_nameless),
    ("search-wire", case_search_wire),
    ("item-golden", case_item_golden),
    ("item-sources", case_item_sources),
    ("unknown-source-kind", case_unknown_source_kind),
    ("quest-detail", case_quest_detail),
    ("character-panel", case_character_panel),
    ("character-armory", case_character_armory),
    ("character-unknown", case_character_unknown),
    ("character-slug", case_character_slug),
    ("character-reputation", case_character_reputation),
    ("character-reputation-file", case_character_reputation_file),
    ("plan-page", case_plan_page),
    ("plan-golden", case_plan_golden),
    ("plan-refusals", case_plan_refusals),
    ("plan-report", case_plan_report),
    ("plan-crash", case_plan_crash),
    ("plan-readonly", case_plan_readonly),
    ("flips-page", case_flips_page),
    ("flips-refusals", case_flips_refusals),
    ("flip-scan-page", case_flip_scan_page),
    ("vendor-watch-page", case_vendor_watch_page),
    ("screens-readonly", case_screens_readonly),
    ("upload-plan", case_upload_plan),
    ("upload-refusals", case_upload_refusals),
    ("upload-bounds", case_upload_bounds),
    ("upload-no-writes", case_upload_no_writes),
    ("upload-no-exec", case_upload_no_exec),
    ("leveling-route", case_leveling_route),
    ("leveling-quests", case_leveling_quests),
    ("leveling-refusals", case_leveling_refusals),
    ("leveling-turnins", case_leveling_turnins),
    ("leveling-drafted", case_leveling_drafted),
    ("leveling-golden", case_leveling_golden),
    ("view-completeness", case_view_completeness),
    ("tooltip", case_tooltip),
    ("http-smoke", case_http_smoke),
    ("unavailable", case_unavailable),
    ("imports", case_imports),
    ("doc-canary-count", case_doc_canary_count),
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
    vendor_dir = module_dir.parent / "vendor"
    if vendor_dir.is_dir():
        sys.path.insert(0, str(vendor_dir))
    import character  # noqa: E402
    import dump  # noqa: E402
    import lua  # noqa: E402
    import quest  # noqa: E402
    import server  # noqa: E402
    import view  # noqa: E402
    import search  # noqa: E402
    from render import html as html_render  # noqa: E402
    # The plan cases dispatch the real engine over a pinned fixture market. It
    # is built once per process: the document is deterministic, so one build
    # serves every case.
    auction = plan_fixture.build(server)
    return Context(module_dir, fixture, server, view, search, html_render,
                   character_fixture=character_fixture, character=character,
                   dump=dump, lua=lua, auction=auction, quest=quest)


def write_golden(ctx):
    golden_dir = ctx.fixture / "golden"
    golden_dir.mkdir(parents=True, exist_ok=True)
    status, _, body, _ = ctx.server.respond(f"/item/{GOLDEN_ITEM}", {},
                                         ctx.read_db, ctx.read_db)
    if status != 200:
        print(f"FAIL write-golden: item status {status}")
        return 1
    path = golden_dir / f"item-{GOLDEN_ITEM}.html"
    path.write_bytes(body)
    print(f"wrote {path} ({len(body)} bytes, sha256 {sha256(body)})")
    # The leveling golden renders the committed gps-canary slice, never the
    # operator's character or the vendored polestar checkout.
    status, text = _leveling_page(
        ctx, {"level": ["48"], "character": ["canary"], "faction": ["Alliance"]},
        NOTTHOTT_HOME=GPS_CANARY)
    if status != 200:
        print(f"FAIL write-golden: leveling status {status} {text[:200]}")
        return 1
    body = text.encode("utf-8")
    path = golden_dir / GOLDEN_LEVELING
    path.write_bytes(body)
    print(f"wrote {path} ({len(body)} bytes, sha256 {sha256(body)})")
    # The auction plan golden renders the pinned auction snapshot, never the
    # operator's own market.
    response = ctx.server.respond("/plan", plan_fixture.visitor_query(),
                                  ctx.read_db, ctx.read_db, auction=ctx.auction)
    if response.status != 200:
        print(f"FAIL write-golden: plan status {response.status}")
        return 1
    path = golden_dir / PLAN_GOLDEN
    path.write_bytes(response.body)
    print(f"wrote {path} ({len(response.body)} bytes, sha256 {sha256(response.body)})")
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
    plan_golden = ctx.fixture / "golden" / PLAN_GOLDEN
    plan_sha = sha256(plan_golden.read_bytes()) if plan_golden.is_file() else "missing"
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True, check=False).stdout.strip()
    except OSError:
        commit = "no-git"
    print(f"fingerprint: commit {commit or 'no-git'} · read model {fixture_sha} · "
          f"golden {golden_sha} · plan golden {plan_sha} · "
          f"python {sys.version.split()[0]}")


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
    canaries = []

    def expect_red(label, code, output, case):
        canaries.append(label)
        return _expect_red(label, code, output, case)

    with tempfile.TemporaryDirectory(prefix="chat-gates-selftest-") as tmp:
        tmp = Path(tmp)

        # 1. Drop the rowid join's name: search-join must go red.
        module_copy = tmp / "module-nojoin"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "search.py",
               "SELECT r.id AS id, r.name AS name, r.item_class AS item_class,",
               "SELECT r.id AS id, NULL AS name, r.item_class AS item_class,")
        code, output = _run_child(module_copy, fixture, "search-join")
        failures += expect_red("search-join canary", code, output, "search-join")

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
        failures += expect_red("item-golden canary", code, output, "item-golden")

        # 3. Drop a schema id: view-completeness must go red.
        module_copy = tmp / "module-noschema"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py", '    "not-found": not_found,\n', "")
        code, output = _run_child(module_copy, fixture, "view-completeness")
        failures += expect_red("view-completeness canary", code, output,
                                "view-completeness")

        # 4. Drop a block renderer: view-completeness must go red as well.
        module_copy = tmp / "module-noblock"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "render/html.py", '    "notice": _notice,\n', "")
        code, output = _run_child(module_copy, fixture, "view-completeness")
        failures += expect_red("block-renderer canary", code, output,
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
        failures += expect_red("source-order canary", code, output,
                                "item-sources")

        # 6. Drop the unlisted-kind notice: unknown-source-kind must go red.
        module_copy = tmp / "module-nokind"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               "    if unlisted:\n", "    if False:\n")
        code, output = _run_child(module_copy, fixture, "unknown-source-kind")
        failures += expect_red("unlisted-kind canary", code, output,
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
        failures += expect_red("armory-caveat canary", code, output,
                                "character-armory")

        # 8. Reach for eval in the dump reader: upload-no-exec must go red.
        module_copy = tmp / "module-eval"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "dump.py", 'def plan(body, content_type=""):',
               'def _unsafe(text):\n    return eval(text)\n\n\n'
               'def plan(body, content_type=""):')
        code, output = _run_child(module_copy, fixture, "upload-no-exec",
                                  character_fixture)
        failures += expect_red("no-eval canary", code, output, "upload-no-exec")

        # 9. Write a file in the request path: upload-no-writes must go red.
        module_copy = tmp / "module-spill"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "dump.py", 'def plan(body, content_type=""):',
               'def _spill(text):\n    open("spill.lua", "w").write(text)\n\n\n'
               'def plan(body, content_type=""):')
        code, output = _run_child(module_copy, fixture, "upload-no-writes",
                                  character_fixture)
        failures += expect_red("no-write canary", code, output, "upload-no-writes")

        # 10. Remove the nesting bound: upload-bounds must go red on 10,000 deep.
        module_copy = tmp / "module-nodeep"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "lua.py",
               "                    if depth > self.limits.max_depth:",
               "                    if False:")
        code, output = _run_child(module_copy, fixture, "upload-bounds",
                                  character_fixture)
        failures += expect_red("depth-bound canary", code, output, "upload-bounds")

        # 11. Remove the character-count bound: upload-bounds must go red.
        module_copy = tmp / "module-nocap"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "dump.py",
               "    if len(characters) > MAX_CHARACTERS:", "    if False:")
        code, output = _run_child(module_copy, fixture, "upload-bounds",
                                  character_fixture)
        failures += expect_red("character-bound canary", code, output,
                                "upload-bounds")
        # 12. Ignore the dump's own reputation file: character-reputation-file
        # must go red, or the page could show an armory key while the table the
        # dump persisted sits unread beside it.
        module_copy = tmp / "module-norepfile"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "character.py",
               '    reputations = _json(folder / f"{slug.split(\'-\')[0]}-reputations.json")',
               "    reputations = None")
        code, output = _run_child(module_copy, fixture, "character-reputation-file",
                                  character_fixture)
        failures += expect_red("reputation-file canary", code, output,
                               "character-reputation-file")


        # 13. Drop the refusal blocks from the leveling page: a refusal must be
        #     a named code on the page, so leveling-route must go red when the
        #     `quest_state_required` notice disappears.
        module_copy = tmp / "module-norefusal"
        shutil.copytree(module_dir, module_copy)
        # The copy needs the wow-leveling CLIs beside it: leveling.py resolves
        # them from the checkout that ships wow-chat, and the canaries run them.
        (module_copy / "wow-leveling").symlink_to(ROOT / "wow-leveling",
                                                  target_is_directory=True)
        _plant(module_copy, "view.py",
               '    for refusal in document.get("refusals") or []:\n'
               '        blocks.append({"kind": "refusal", "code": refusal.get("code"),',
               '    for refusal in ():\n'
               '        blocks.append({"kind": "refusal", "code": refusal.get("code"),')
        code, output = _run_child(module_copy, fixture, "leveling-route",
                                  character_fixture)
        failures += expect_red("leveling-refusal canary", code, output,
                               "leveling-route")

        # 14. Drop the quest-id bound: leveling-turnins must go red, or a visitor
        #     could hand the subprocess an unbounded id list.
        module_copy = tmp / "module-noidcap"
        shutil.copytree(module_dir, module_copy)
        (module_copy / "wow-leveling").symlink_to(ROOT / "wow-leveling",
                                                  target_is_directory=True)
        _plant(module_copy, "server.py",
               "    if len(ids) > leveling.MAX_QUEST_IDS:", "    if False:")
        code, output = _run_child(module_copy, fixture, "leveling-turnins",
                                  character_fixture)
        failures += expect_red("quest-id bound canary", code, output,
                               "leveling-turnins")

        # 15. Drop the host-dependency gate: leveling-drafted must go red. A
        #     host with no Node that answers `guide_not_drafted` tells the
        #     operator to run a batch job it cannot run, which is the exact
        #     confusion the named dependency codes exist to prevent.
        module_copy = tmp / "module-nonode"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "drafted.py",
               '    if shutil.which("node") is None:', "    if False:")
        code, output = _run_child(module_copy, fixture, "leveling-drafted",
                                  character_fixture)
        failures += expect_red("drafted-host-gate canary", code, output,
                               "leveling-drafted")

        # 16. Return servable text unsanitised: leveling-drafted must go red.
        #     Playtest lines quote absolute guide paths, so a page that keeps
        #     them leaks the operator's filesystem.
        module_copy = tmp / "module-nosanitise"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "drafted.py",
               '    return ABS_PREFIX.sub("", str(text))', "    return str(text)")
        code, output = _run_child(module_copy, fixture, "leveling-drafted",
                                  character_fixture)
        failures += expect_red("drafted-path-sanitiser canary", code, output,
                               "leveling-drafted")

        # 17. Quote a stale count in a doc: doc-canary-count must go red and
        # name the stale file and line, or the contract keeping the prose true
        # is itself unproven.
        module_copy = tmp / "module-staledoc"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "README.md",
               "# every planted defect must fail",
               "# eleven planted defects must fail")
        code, output = _run_child(module_copy, fixture, "doc-canary-count")
        failures += expect_red("doc-canary-count canary", code, output,
                               "doc-canary-count")
        if "README.md:" not in output:
            print("FAIL doc-canary-count canary: red without naming the stale doc")
            failures += 1

    if tuple(canaries) != CANARY_LABELS:
        print("FAIL self-test: planted canaries do not match CANARY_LABELS")
        print(f"  executed: {canaries}")
        print(f"  declared: {list(CANARY_LABELS)}")
        failures += 1

        # 12. Drop the plan schema from the map: /plan must stop rendering and
        # the case must go red. This is the "unmapped schema id" defect — the
        # page cannot fall back to a raw JSON dump or a generic block.
        module_copy = tmp / "module-noplanschema"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    "wow-auction-plan/1": auction_plan_page,\n', "")
        code, output = _run_child(module_copy, fixture, "plan-page")
        failures += expect_red("plan-schema canary", code, output, "plan-page")

        # 13. Put the engine's stderr on the page: the crash case must go red,
        # because the visitor would then be reading a traceback.
        module_copy = tmp / "module-leaktrace"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '        notice or "The plan engine could not answer this request. Nothing is "\n'
               '                  "priced here rather than showing a stale or guessed plan.")',
               '        notice or ("The plan engine could not answer this request: " + detail))')
        code, output = _run_child(module_copy, fixture, "plan-crash")
        failures += expect_red("traceback canary", code, output, "plan-crash")

        # 14. Let the engine write its document file: the read-only case must go
        # red, because a request would then have a side effect.
        module_copy = tmp / "module-writesout"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '        command.extend(["--out", os.devnull])',
               '        command.extend(["--out", os.path.join(os.getcwd(), "plan.json")])')
        code, output = _run_child(module_copy, fixture, "plan-readonly")
        failures += expect_red("plan-no-write canary", code, output, "plan-readonly")

        # 16. Drop the machine mode from the dispatch: every screen beyond the
        # plan must go red, because a text-mode engine answers something that
        # is not the screen's schema.
        module_copy = tmp / "module-nojson"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '    command = [sys.executable, str(Path(auction.scripts) / script), "--json"]',
               '    command = [sys.executable, str(Path(auction.scripts) / script), ""]')
        code, output = _run_child(module_copy, fixture, "flip-scan-page")
        failures += expect_red("screen-machine-mode canary", code, output,
                                "flip-scan-page")

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print(f"PASS self-test: every planted defect failed its case ({len(canaries)})")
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
