#!/usr/bin/env python3
"""absence_gate.py — six judged surfaces, each naming what is missing.

The audit of missing values found eleven phrasings for the same idea ("no known
source", "Icon not read", "level unrecorded", "no effect recorded", "(not in
this database)", …). The first fix put one closed-set registry in
`wow-site/absence.py` and printed one phrase per reason code, which made a file
the probe never wrote and a cache nobody hashed share the words "not recorded in
this build". The owner's decision is per-surface prose: each surface gets the
sentence its reader needs, and the reason code stays the machine's answer.

Checks:

  registry-shape   the reason set is still exactly `not_recorded`,
                   `not_computed`, `no_data`, `not_applicable`; every fallback
                   phrase is a non-empty fragment; no fallback equals a refused
                   literal. Two codes sharing a phrase is no longer a failure:
                   the codes are machine answers, not reader prose.
  surface-sentences  `absence.SURFACES` names the judged surfaces (the patch
                   log's size and digest, the client export cell, the quest's
                   unread sharable bit, the addon dump's display name, the two
                   leveling exports, the comments roster's colour). Each
                   sentence is a fragment, is not a bare reason code or a
                   fallback phrase, and names the thing that is missing — the
                   gate holds its own subject words, so a rewording that drops
                   "sha256" or "display name" goes red.
  rendered-phrases every seeded page is rendered through the real view and
                   renderer; each fallback phrase and each surface sentence
                   found in the visible text is listed; every other known
                   absence phrasing (and `N/A`, `None`, `null`) is a failure,
                   because a literal that names an absence is how the eleven
                   happened
  surface-rendered every surface sentence reaches a seeded page. A sentence
                   nobody renders is a sentence nobody checked, and a constant
                   that is not wired to a call site cannot be proved.
  consumers        every reason code is requested by a rendered page (a runtime
                   count of `absence.phrase` calls, so a code nobody asks for
                   cannot hide) and its phrase appears in the output.
  census-verdicts  four fixture pages, one per census verdict, drawn from the
                   census by `testing/precedence_gate.py`'s own resolver. A page
                   whose reader finds an empty table must say the export holds
                   the table with zero rows; a table the census does not hold
                   names no table instead. The four sentences are distinct and
                   each must be the sentence its verdict earns and reach a
                   rendered page; planting a "no table" sentence on the
                   zero-rows fixture (or a sentence naming no table on the
                   missing-table fixture) turns the gate red by case name.

Seeded pages are the committed fixture's own pages (`/item/868`,
`/item/11726`, `/quest/868`, `/quest/100`, `/set/1`, `/spell/1022`,
`/timeline`, `/plan`, `/plan?report=1`) plus documents the gate removes one
fact from and draws through the same renderer: a client export row with null
columns, a patch-log source with no file behind it, a client quest record whose
sharable bit was not decoded, a dump row with no display name, an open-quest row
with no title or startable flag, a turn-in row with no endpoint, a roster member
with no class colour, an unreadable client table (the icon's `no_data` answer),
a quest record whose level is gone, and a plan report with a null return over a
zero spend and over a real spend.

`Sharable` / `Not sharable` are not absences and are not denied: they are the
client's flags bit, and the page draws the row only where the bit was read.
Data the ledger prints verbatim (a timeline label that says "unrecorded") is
the ledger's wording, not a sentence this site chose.

Exit 0 pass, 1 failure, 2 usage or a failed self-test.

Run: python3 testing/absence_gate.py
     python3 testing/absence_gate.py --json
     python3 testing/absence_gate.py --self-test
"""
from __future__ import annotations

import argparse
import collections
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
from html import unescape
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[1])
DEFAULT_MODULE = ROOT / "wow-site"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"

# The closed set the card fixed. A fifth code is a decision, not a spelling.
REQUIRED = ("not_recorded", "not_computed", "no_data", "not_applicable")

# Every phrasing the audit found, plus the two Python reprs an f-string leaks.
# The scan removes fallback phrases and surface sentences from the text first,
# so a registered sentence can never trip its own check. "Not sharable" is
# absent on purpose: it is a fact about the client's flags bit, and
# `_quest_facts` draws the row only when the bit was read.
UNREGISTERED = (
    ("no known source", re.compile(r"(?i)\bno known source\b")),
    ("Icon not read", re.compile(r"(?i)\bicon not read\b")),
    ("level unrecorded", re.compile(r"(?i)\blevel unrecorded\b")),
    ("not captured", re.compile(r"(?i)\bnot captured\b")),
    ("price not recorded", re.compile(r"(?i)\bprice not recorded\b")),
    ("no vendor price", re.compile(r"(?i)\bno vendor price\b")),
    ("(not in this database)", re.compile(r"(?i)\bnot in this database\b")),
    ("no effect recorded", re.compile(r"(?i)\bno effect recorded\b")),
    ("not recorded", re.compile(r"(?i)\bnot recorded\b")),
    ("N/A", re.compile(r"(?i)(?<![a-z])n/a(?![a-z])")),
    ("None", re.compile(r"\bNone\b")),
    ("null", re.compile(r"(?i)\bnull\b")),
)

# The gate's own copy of what each surface's sentence must name. The words live
# here, not in `absence.py`: a case that compared the module's sentence to
# itself would pass through any rewording, and this is the check that the
# rewording stayed honest. Surface ids match `absence.SURFACES`.
SURFACE_CHECKS = (
    ("timeline-file", ("file", "size")),
    ("timeline-digest", ("sha256",)),
    ("client-fact", ("name",)),
    ("quest-sharable", ("sharable bit",)),
    ("dump-name", ("display name",)),
    ("leveling-quest", ("title", "startable", "endpoints")),
    ("comments-colour", ("class colour",)),
)


def _site_gates():
    """The fixture harness, loaded by path so the gate runs from any cwd."""
    path = HERE.parent / "site_gates.py"
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("absence_gate_site_gates", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"absence_gate: cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _precedence():
    """The census verdict resolver, loaded by path so the gate runs from any cwd."""
    path = HERE.parent / "precedence_gate.py"
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("absence_gate_precedence", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"absence_gate: cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verdict_cases():
    """The four verdict names, in the resolver's own order."""
    return tuple(verdict for verdict, _ in _precedence().FIXTURE_TABLES)


def verdict_fixtures(root):
    """One fixture per verdict, with the sentence the census earns.

    The verdict and row count are computed, never written by hand: a fixture
    that says "zero rows" for a table the census holds with rows is a defect the
    check below catches by case name.
    """
    pg = _precedence()
    census, readers = pg.census_document(root), pg.reader_tables(root)
    fixtures = []
    for case, table in pg.FIXTURE_TABLES:
        verdict, rows = pg.census_verdict(table, census, readers)
        fixtures.append({"case": case, "table": table, "verdict": verdict,
                         "sentence": pg.verdict_sentence(verdict, table, rows)})
    return fixtures


def load_verdicts(path, root):
    """Fixtures from `--verdicts` (the self-test's plantable copy) or the census."""
    if path is None:
        return verdict_fixtures(root)
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise SystemExit("absence_gate: --verdicts must hold a JSON list")
    return [{"case": str(row["case"]), "table": str(row["table"]),
             "sentence": str(row["sentence"])} for row in raw]


def check_verdicts(fixtures, root, pages):
    """Every verdict's fixture says the sentence its census verdict earns."""
    pg = _precedence()
    problems = []
    try:
        census, readers = pg.census_document(root), pg.reader_tables(root)
    except ValueError as exc:
        return [f"census-verdicts: {exc}"]
    text = "\n".join(_visible(body) for _, body, _ in pages)
    seen = {}
    for fixture in fixtures:
        case, table, sentence = (fixture["case"], fixture["table"],
                                 fixture["sentence"])
        seen[case] = sentence
        verdict, rows = pg.census_verdict(table, census, readers)
        want = pg.verdict_sentence(verdict, table, rows)
        if table not in sentence:
            problems.append(
                f"census-verdicts: {case} names no table; a page must say which"
                f" table the census holds, and {verdict} requires {want!r}")
        elif sentence != want:
            problems.append(
                f"census-verdicts: {case} prints {sentence!r} for {table}, but"
                f" the census says {verdict} ({rows} rows); the page must say"
                f" {want!r}")
        if sentence not in text:
            problems.append(
                f"census-verdicts: {case} sentence {sentence!r} reached no"
                " rendered page")
    for case in verdict_cases():
        if case not in seen:
            problems.append(
                f"census-verdicts: no fixture for {case}; all four verdicts must"
                " be distinguishable on a rendered page")
    if len(set(seen.values())) != len(seen):
        problems.append("census-verdicts: two cases print the same sentence; the"
                        " four verdicts must be distinguishable")
    return problems


def _visible(body):
    """The text a reader sees: no tags, no scripts, entities resolved."""
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", body)
    return unescape(re.sub(r"(?s)<[^>]+>", " ", body))


def _seed_pages(ctx, sg, verdicts):
    """Every seeded page as `(label, html, status)`.

    Real fixture pages first, then documents with one fact removed, drawn by
    the same renderer the route uses. The route pages are the fixture's own
    bytes; the documents are the audit's "render from a row with the value
    gone" shape, and together they prove every judged surface.
    """
    pages = []

    def add(label, response):
        pages.append((label, response.body.decode("utf-8", "replace"),
                      response.status))

    def document(label, blocks):
        pages.append((label, ctx.html.render(blocks, fragment=True), 200))

    for path in ("/item/868", "/item/11726", "/quest/868", "/quest/100",
                 "/set/1", "/spell/1022", "/timeline"):
        add(path, ctx.server.respond(path, {}, ctx.read_db, ctx.read_db))
    add("/plan", ctx.server.respond(
        "/plan", sg.plan_fixture.visitor_query(), ctx.read_db, ctx.read_db,
        auction=ctx.auction))
    add("/plan?report=1", ctx.server.respond(
        "/plan", sg.plan_fixture.visitor_query(report="1"), ctx.read_db,
        ctx.read_db, auction=ctx.auction))

    # The client's table cannot be read on this host: the icon placeholder is
    # the site saying `no_data`, not "the client records no icon".
    unreadable = ctx.view._item_card(
        {"name": "Synthetic", "quality": 2}, compact=True,
        icon={"none": "unreadable"})
    document("document: icon, client table unreadable", [unreadable])

    # A client record whose name, quality and item level are null columns: the
    # build carries the row and not the facts.
    document("document: client row, null columns",
             ctx.view._client_blocks(
                 {"id": 1, "name": "Absence probe"},
                 {"status": "resolved", "build": "probe", "icon": {},
                  "item": {"name": None, "quality": None,
                           "item_level": None}}))

    # The patch log's source with no file behind it: a size of zero is a file
    # the probe never wrote, and a null digest is a dump never hashed.
    document("document: timeline source, no file",
             ctx.view.timeline_page({
                 "builds": [], "hotfixes": {}, "prehistory": [],
                 "server": {"available": True,
                            "source": {"dump": "probe.sql", "bytes": 0,
                                       "sha256": None},
                            "counts": {"updates": 0, "released": 0},
                            "groups": []}}))

    # The client carries quest flags and the decode did not produce the bit.
    document("document: quest facts, sharable bit unread",
             ctx.view._quest_facts({"facts": {"flags": 8, "sharable": None}}))

    # A dump row with no display name, with and without a key.
    rows = ctx.view._dump_rows({"characters": [
        {"name": None, "key": "probe-key", "level": 40, "race": "Gnome",
         "class": "Warrior", "realm": "Probe", "completed": None,
         "captured": None},
        {"name": None, "key": None, "level": 40, "race": None,
         "class": None, "realm": None, "completed": None, "captured": None},
    ]})
    document("document: dump row, no display name",
             [{"kind": "section", "title": "Dump", "columns": ["Name"],
               "rows": rows}])

    # An open-quest row with no title and no startable flag.
    document("document: open quest, no title or startable",
             ctx.view._quest_blocks({"quests": {"status": "ok", "guides": [{
                 "guide": "Probe", "done": 0, "total": 1,
                 "open": [{"title": None, "id": 2, "level": 10,
                           "startable": None}]}]}}))

    # A turn-in row with no endpoint name, title or zone-differs flag.
    document("document: turn-in, no endpoint",
             ctx.view.quest_endpoints({"endpoints": [
                 {"title": None, "level": 10,
                  "accept": {"name": None, "zone": "Elwynn"},
                  "turnin": None, "zone_differs": None}]}))

    # The same two rows as the builder emits them. The probes above pass a bare
    # null to the view, which proves the safety net; these run the leveling
    # builder with its subprocess stubbed, so the judged sentences are proved
    # where the call site actually writes them.
    leveling = sys.modules.get("leveling")
    if leveling is not None:
        real_run = leveling.run

        def fake_run(tool, args):
            if tool == "next_open_quests":
                payload = {"tool": "next_open_quests", "guides": [{
                    "guide": "Probe", "done": 0, "total": 1,
                    "open": [{"id": 2, "title": None, "level": 10,
                              "startable": None}]}]}
            else:
                payload = [{"id": 2, "title": None, "level": 10,
                            "accept": {"name": None, "zone": "Elwynn"},
                            "turnin": None, "turnin_zone_differs_from_grant": None}]
            return types.SimpleNamespace(stdout=json.dumps(payload),
                                         stderr="", returncode=0)

        leveling.run = fake_run
        try:
            document("document: open quest, builder",
                     ctx.view._quest_blocks(
                         {"quests": leveling.quests_section(
                             10, "Alliance", "probe-slug")}))
            document("document: turn-in, builder",
                     ctx.view.quest_endpoints(leveling.turnins([2])))
        finally:
            leveling.run = real_run

    # A roster member with no class colour: drawn, with a plain disc that says
    # the roster never recorded the colour rather than the grey that reads as
    # one.
    original = ctx.server.comments.cast
    ctx.server.comments.cast = lambda: [
        {"id": "probe-c", "name": "Vex", "race": "Orc", "class": "Hunter",
         "level": 45, "faction": "Horde", "colour": None, "guild": "",
         "played_since": ""}]
    try:
        block = ctx.server.comments.block(
            "item", 4242, {"name": "Absence probe", "quality_name": "Rare"})
    finally:
        ctx.server.comments.cast = original
    if block:
        document("document: comments, no class colour", [block])

    # A client quest record whose level is gone: the difficulty bands are this
    # site's arithmetic over the level, so they were not computed.
    quest = copy.deepcopy(ctx.quest.answer(ctx.read_db, 868))
    quest["facts"]["difficulty"] = []
    document("document: quest, level gone", ctx.view.blocks("quest-page", quest))

    # The report's return is a ratio over a spend. Nothing spent makes it
    # meaningless; a spend with no ratio means the producer never computed it.
    report = sg.plan_fixture.document(ctx.server, ctx.auction,
                                      ctx.server.REPORT_SCRIPT)
    for label, spend in (("document: report, nothing spent", 0),
                         ("document: report, ratio not computed", 2000)):
        probe = copy.deepcopy(report)
        probe["headline"]["roi"] = None
        probe["headline"]["spend_copper"] = spend
        document(label, ctx.view.blocks("wow-auction-report/1", probe))

    # Four pages whose reader met a client table: one per census verdict. The
    # sentences are composed by `precedence_gate.py` from the census, so the
    # zero-rows page cannot quietly become a "no table" page.
    for entry in verdicts:
        pages.append((f"document: census verdict {entry['case']}",
                      entry["sentence"], 200))
    return pages


def _sentence_problems(name, sentence, needles, fallback_values):
    """One surface sentence: a fragment, not a placeholder, naming its subject."""
    problems = []
    if not isinstance(sentence, str) or not sentence.strip():
        return [f"surface-sentences: {name!r} has no sentence"]
    if sentence != sentence.strip() or sentence.endswith("."):
        problems.append("surface-sentences: {!r} is {!r}; a sentence is a "
                        "fragment, without padding or a full stop"
                        .format(name, sentence))
    folded = sentence.casefold()
    if folded in {code.casefold() for code in REQUIRED} \
            or folded in fallback_values:
        problems.append("surface-sentences: {!r} is the placeholder {!r}; the "
                        "surface must name what is missing"
                        .format(name, sentence))
    if len(sentence.split()) < 2:
        problems.append("surface-sentences: {!r} is a bare word, not a sentence"
                        .format(name))
    missing = [needle for needle in needles if needle.casefold() not in folded]
    if missing:
        problems.append(
            "surface-sentences: {!r} does not name {}; its sentence is {!r}"
            .format(name, " or ".join(repr(needle) for needle in missing),
                    sentence))
    return problems


def _registry_problems(registry):
    """The registry's fallback shape and the judged surface sentences."""
    problems = []
    reasons = tuple(getattr(registry, "REASONS", ()))
    phrases = dict(getattr(registry, "PHRASES", {}))
    if reasons != REQUIRED:
        problems.append("registry-shape: the reason set is {}; the closed set is "
                        "{}".format(list(reasons), list(REQUIRED)))
    for code in REQUIRED:
        if code not in phrases:
            problems.append(f"registry-shape: {code!r} has no fallback phrase")
    for code, value in sorted(phrases.items()):
        if not isinstance(value, str) or not value.strip():
            problems.append(f"registry-shape: {code!r} has no fallback phrase")
        elif value != value.strip() or value.endswith("."):
            problems.append("registry-shape: {!r} is {!r}; a phrase is a "
                            "fragment, without padding or a full stop"
                            .format(code, value))
    values = {str(value).casefold() for value in phrases.values()}
    for value in values:
        for label, pattern in UNREGISTERED:
            if pattern.fullmatch(value):
                problems.append("registry-shape: a fallback phrase equals {!r}, "
                                "which is the wording this gate refuses"
                                .format(label))

    surfaces = getattr(registry, "SURFACES", None)
    if not isinstance(surfaces, dict):
        problems.append("surface-sentences: `absence.SURFACES` is missing or "
                        "not a mapping")
        return problems
    for name, needles in SURFACE_CHECKS:
        entries = surfaces.get(name)
        if not entries:
            problems.append(f"surface-sentences: {name!r} has no sentence")
            continue
        for sentence in entries:
            problems.extend(
                _sentence_problems(name, sentence, (), values))
        # The surface's subject words may be spread over more than one
        # sentence (the leveling surface words two exports); the surface as a
        # whole must name every subject the gate holds for it.
        joined = " ".join(str(entry) for entry in entries).casefold()
        missing = [needle for needle in needles if needle.casefold() not in joined]
        if missing:
            problems.append(
                "surface-sentences: {!r} does not name {}; its sentences are "
                "{!r}".format(name,
                              " or ".join(repr(needle) for needle in missing),
                              list(entries)))
    known = {name for name, _ in SURFACE_CHECKS}
    for name in sorted(set(surfaces) - known):
        problems.append(f"surface-sentences: {name!r} is not a judged surface "
                        "this gate knows; a new surface is a decision")
    return problems


def _sentences(registry):
    """Every `(surface, sentence)` the module declares, in declaration order."""
    surfaces = getattr(registry, "SURFACES", {}) or {}
    out = []
    for name, entries in surfaces.items():
        for sentence in entries:
            if isinstance(sentence, str) and sentence:
                out.append((name, sentence))
    return out


def _scan(pages, registry):
    """Per page: the registered wording it rendered, and any unregistered one."""
    phrases = dict(getattr(registry, "PHRASES", {}))
    registered = [(code, str(value)) for code, value in phrases.items()]
    registered += _sentences(registry)
    ordered = sorted(registered, key=lambda row: -len(row[1]))
    seen, problems, rendered = [], [], set()
    for label, body, status in pages:
        if status != 200:
            problems.append(f"seed: {label} answered {status}, not 200")
        text = _visible(body)
        counts = collections.Counter()
        for key, value in ordered:
            if value and value in text:
                counts[key] += text.count(value)
                text = text.replace(value, " ")
        seen.append((label, counts))
        # A sentence may ride in a tooltip attribute, which `_visible` strips;
        # the raw body is the second place a reader can meet it.
        raw = unescape(body)
        for name, sentence in _sentences(registry):
            if sentence in raw:
                rendered.add((name, sentence))
        for label_, pattern in UNREGISTERED:
            match = pattern.search(text)
            if match:
                problems.append(
                    "{}: rendered {!r}, which no absence sentence owns (a "
                    "literal, not a phrase() or missing() call)".format(
                        label, match.group(0)))
    return seen, problems, rendered


def check(module_dir, fixture, verdicts=None):
    """Render the seeds, scan them, and return the result tuple."""
    sg = _site_gates()
    ctx = sg.load_context(module_dir, fixture)
    fixtures = load_verdicts(verdicts, ROOT)
    registry = sys.modules.get("absence")
    if registry is None:
        return (["seed: the site modules imported no `absence` module"], [], {},
                set(), sg, ctx, fixtures)
    problems = _registry_problems(registry)

    calls = collections.Counter()
    real = registry.phrase

    def counting(code):
        calls[code] += 1
        return real(code)

    registry.phrase = counting
    try:
        pages = sg._with_fixture_home(_seed_pages, ctx, sg, fixtures)
    finally:
        registry.phrase = real

    seen, scan_problems, rendered = _scan(pages, registry)
    problems.extend(scan_problems)
    problems.extend(check_verdicts(fixtures, ROOT, pages))

    for name, _needles in SURFACE_CHECKS:
        for sentence in (getattr(registry, "SURFACES", {}) or {}).get(name, ()):
            if (name, sentence) not in rendered:
                problems.append(
                    f"surface-rendered: {name!r} never rendered {sentence!r} on "
                    "a seeded page; that sentence is not wired to a call site")

    codes = list(dict.fromkeys([*REQUIRED, *getattr(registry, "REASONS", ()),
                                *registry.PHRASES]))
    for code in codes:
        if calls[code] == 0:
            problems.append("consumers: registry entry {!r} has no consumer: no "
                            "seeded page called phrase({!r})".format(code, code))
        elif not any(counts[code] for _, counts in seen):
            problems.append("consumers: registry entry {!r} was requested but "
                            "never rendered".format(code))
    if not any(sum(counts.values()) for _, counts in seen):
        problems.append("rendered-phrases: no absence phrase was rendered on any "
                        "seeded page")
    return problems, seen, registry, rendered, sg, ctx, fixtures


def _report(problems, seen, registry, rendered, as_json, fixtures=()):
    phrases = getattr(registry, "PHRASES", {}) if registry else {}
    order = [code for code in getattr(registry, "REASONS", ()) if code in phrases]
    totals = collections.Counter()
    for _, counts in seen:
        totals.update(counts)
    surfaces = getattr(registry, "SURFACES", {}) if registry else {}
    pages = []
    for label, counts in seen:
        pages.append({
            "page": label,
            "phrases": [{"phrase": phrases[code], "reason": code,
                         "count": counts[code]}
                        for code in order if counts[code]],
        })
    if as_json:
        print(json.dumps({"ok": not problems, "problems": problems,
                          "registry": {code: phrases[code] for code in order},
                          "surfaces": {name: list(entries)
                                       for name, entries in surfaces.items()},
                          "verdicts": list(fixtures),
                          "pages": pages}, indent=1, sort_keys=True))
        return
    verb = "PASS" if not problems else "FAIL"
    print(f"{verb} absence-registry: {len(surfaces)} surfaces, "
          f"{len(order)} fallback phrases, {len(seen)} seeded pages, "
          f"{len(problems)} problem(s)")
    if fixtures:
        print("census verdicts (one rendered sentence per case)")
        for entry in fixtures:
            print(f'  {entry["case"]:<14} "{entry["sentence"]}"')
    print("surfaces")
    for name, entries in surfaces.items():
        for sentence in entries:
            state = ("rendered" if (name, sentence) in rendered
                     else "NOT RENDERED")
            print(f"  {name:<17} {state:<12} \"{sentence}\"")
    if order:
        print("fallback phrases")
        for code in order:
            print('  {:<15} "{}"  rendered {} time(s) on {} page(s)'.format(
                code, phrases[code], totals[code],
                sum(1 for _, counts in seen if counts[code])))
    print("seeded pages")
    for label, counts in seen:
        shown = "; ".join('"{}" ({}) x{}'.format(phrases[code], code,
                                                 counts[code])
                          for code in order if counts[code])
        print(f"  {label:<46} {shown or 'no fallback phrase'}")
    for problem in problems:
        print(f"FAIL {problem}")


def _plant(path, old, new):
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"self-test: {old!r} appears {text.count(old)} times in "
                         f"{path.name}, not once")
    path.write_text(text.replace(old, new), encoding="utf-8", newline="")


def _expect(condition, label, code, output):
    if condition:
        print(f"PASS self-test: {label}")
        return 0
    print(f"FAIL self-test: {label} (exit {code})")
    print(output.strip()[:900])
    return 1


# One planted placeholder per judged surface: reverting a sentence to the old
# registry wording must turn the gate red and name the surface whose sentence
# degraded. Anchors are the assignment lines, so a reworded sentence moves the
# anchor with it.
SURFACE_CANARIES = (
    ("timeline-file",
     ('TIMELINE_SIZE_UNWRITTEN = "the probe wrote no file, so it has no size"',
      'TIMELINE_SIZE_UNWRITTEN = "not applicable"')),
    ("timeline-digest",
     ('TIMELINE_DIGEST_UNTAKEN = "the dump\'s sha256 was never taken"',
      'TIMELINE_DIGEST_UNTAKEN = "not applicable"')),
    ("client-fact",
     ('return f"the build does not carry the {field}"',
      'return "not applicable"')),
    ("quest-sharable",
     ("QUEST_SHARABLE_UNREAD = \"the sharable bit was never read from the "
      "client's flags\"",
      'QUEST_SHARABLE_UNREAD = "not applicable"')),
    ("dump-name",
     ('DUMP_NAME_UNRECORDED = "the dump recorded no display name for this '
      'character"',
      'DUMP_NAME_UNRECORDED = "not applicable"')),
    ("leveling-quest",
     ('QUEST_ENDPOINTS_UNRECORDED = "the export carries no endpoints for this '
      'quest"',
      'QUEST_ENDPOINTS_UNRECORDED = "not applicable"')),
    ("comments-colour",
     ('CLASS_COLOUR_UNRECORDED = "the roster recorded no class colour"',
      'CLASS_COLOUR_UNRECORDED = "not applicable"')),
)


def self_test(module_dir, fixture):
    """Each planted defect must turn the gate red for its own reason."""
    failures = 0
    with tempfile.TemporaryDirectory(prefix="absence-gate-") as tmp:
        tmp = Path(tmp)

        def copy_tree(name):
            """A throwaway tree with the site and the timeline document."""
            root = tmp / name
            shutil.copytree(module_dir, root / "wow-site",
                            ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT / "wow-timeline" / "data",
                            root / "wow-timeline" / "data")
            return root / "wow-site"

        def run(copy, verdicts=None):
            command = [sys.executable, str(HERE), "--module-dir", str(copy),
                       "--fixture", str(fixture)]
            if verdicts is not None:
                command += ["--verdicts", str(verdicts)]
            done = subprocess.run(command, capture_output=True, text=True,
                                  cwd=str(ROOT))
            return done.returncode, done.stdout + done.stderr

        # 0. The control: the tree as it stands is green, so a red canary is
        #    the plant and not the copy.
        code, output = run(copy_tree("clean"))
        failures += _expect(code == 0 and "PASS absence-registry" in output,
                            "clean copy is green", code, output)

        # 1. A literal that names an absence. The page must go red and name it.
        copy = copy_tree("literal")
        _plant(copy / "view.py",
               '_cell(absence.named(row.get("effect"),\n'
               '                                          absence.EFFECT_UNRECORDED))',
               '_cell("N/A")')
        code, output = run(copy)
        failures += _expect(code != 0 and "N/A" in output,
                            "a planted 'N/A' turns it red", code, output)

        # 2. Every judged surface: revert its sentence to a placeholder and
        #    require the gate red naming that surface, not another one.
        for name, (old, new) in SURFACE_CANARIES:
            copy = copy_tree("surface-" + name)
            _plant(copy / "absence.py", old, new)
            code, output = run(copy)
            failures += _expect(
                code != 0 and f"surface-sentences: {name!r}" in output,
                f"a placeholder on {name} turns it red naming the surface",
                code, output)

        # 3. An entry nobody consumes. Adding one must turn it red by name.
        copy = copy_tree("unused")
        _plant(copy / "absence.py",
               'REASONS = ("not_recorded", "not_computed", "no_data", "not_applicable")',
               'REASONS = ("not_recorded", "not_computed", "no_data", '
               '"not_applicable", "spare")')
        _plant(copy / "absence.py",
               '"not_applicable": "not applicable",\n}',
               '"not_applicable": "not applicable",\n'
               '    "spare": "nobody asks for this phrase",\n}')
        code, output = run(copy)
        failures += _expect(code != 0 and "no consumer" in output
                            and "spare" in output,
                            "an entry with no consumer turns it red", code, output)

        # 4. The census verdicts: plant the two shapes the zero-rows rule
        #    exists for. Each fixture is written to scratch first, so the
        #    planted sentence is the defect and the clean control is not the
        #    thing being corrupted.
        clean_verdicts = verdict_fixtures(ROOT)

        def planted(case, sentence, label):
            nonlocal failures
            copy = copy_tree("verdict-" + label)
            fixtures = [dict(entry) for entry in clean_verdicts]
            next(entry for entry in fixtures
                 if entry["case"] == case)["sentence"] = sentence
            path = tmp / (label + ".json")
            path.write_text(json.dumps(fixtures, indent=2), encoding="utf-8")
            code, output = run(copy, path)
            return _expect(code != 0 and f"census-verdicts: {case}" in output,
                           f"a planted {label} turns it red naming {case}",
                           code, output)

        # A zero-row table printed as "no table": empty is not missing.
        failures += planted("zero-rows",
                            _precedence().verdict_sentence("missing-table",
                                                          "QuestObjective"),
                            "zero-rows-no-table")
        # A missing table's page naming no table at all.
        failures += planted("missing-table", "the client census holds no table",
                            "missing-table-no-name")
    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print("PASS self-test: every planted defect failed the gate")
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Six judged absence surfaces, each naming what is missing.")
    parser.add_argument("--module-dir", default=str(DEFAULT_MODULE),
                        help=f"the site package (default: {DEFAULT_MODULE})")
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE),
                        help=f"the committed read model (default: {DEFAULT_FIXTURE})")
    parser.add_argument("--self-test", action="store_true",
                        help="plant each defect and require the gate to catch it")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--verdicts", metavar="FIXTURES.json",
                        help="override the census verdict fixtures (self-test)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    module_dir = Path(args.module_dir)
    fixture = Path(args.fixture)
    if not (module_dir / "absence.py").is_file():
        print(f"absence_gate: no absence.py under {module_dir}", file=sys.stderr)
        return 2
    if not (fixture / "read.db").is_file():
        print(f"absence_gate: no read.db under {fixture}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(module_dir, fixture)
    try:
        problems, seen, registry, rendered, _sg, _ctx, fixtures = check(
            module_dir, fixture, args.verdicts)
    except Exception:
        import traceback
        traceback.print_exc()
        return 1
    _report(problems, seen, registry, rendered, args.json, fixtures)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
