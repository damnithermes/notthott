#!/usr/bin/env python3
"""absence_gate.py — one vocabulary for every absence phrase, and a consumer for each.

The audit of missing values found eleven phrasings for the same idea ("no known
source", "Icon not read", "level unrecorded", "no effect recorded", "(not in
this database)", …). That proliferation is why each bug had to be found by
hand: nothing knew what the site says when it does not know something, so
nobody could ask "is every absence phrase true?". `wow-site/absence.py` is the
one registry now, and this gate holds it to its contract.

Checks:

  registry-shape   the reason set is exactly `not_recorded`, `not_computed`,
                   `no_data`, `not_applicable`; every phrase is a non-empty
                   fragment; no two entries share a phrase (in any case); no
                   phrase collides with a phrasing the gate refuses
  rendered-phrases every seeded page is rendered through the real view and
                   renderer; each registry phrase found in the visible text is
                   listed with its reason; every other known absence phrasing
                   (and `N/A`, `None`, `null`) is a failure, because a literal
                   that names an absence is how the eleven happened
  consumers        every registry code is requested by a rendered page (a
                   runtime count of `absence.phrase` calls, so a code nobody
                   asks for cannot hide) and its phrase appears in the output
                   (a call whose result the renderer dropped is not a consumer)

Seeded pages are the committed fixture's own pages (`/item/868`,
`/item/11726`, `/quest/868`, `/quest/100`, `/set/1`, `/spell/1022`,
`/timeline`, `/plan`, `/plan?report=1`) plus documents the gate removes one
fact from and draws through the same renderer: an unreadable client table (the
icon's `no_data` answer), a client quest record whose level is gone (the
difficulty bands are this site's arithmetic, so they were `not_computed`), and
a plan report with a null return over a zero spend (`not_applicable`) and over
a real spend (`not_computed`).

`Sharable` / `Not sharable` are not absences and are not denied: they are the
client's flags bit, and the page draws the row only where the bit was read.
Data the ledger prints verbatim (a timeline label that says "unrecorded") is
the ledger's wording, not a phrase this site chose.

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
from html import unescape
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[1])
DEFAULT_MODULE = ROOT / "wow-site"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"

# The closed set the card fixed. A fifth code is a decision, not a spelling.
REQUIRED = ("not_recorded", "not_computed", "no_data", "not_applicable")

# Every phrasing the audit found, plus the two Python reprs an f-string leaks.
# The scan removes registry phrases from the text first, so a registry value
# can never trip its own check. "Not sharable" is absent on purpose: it is a
# fact about the client's flags bit, and `_quest_facts` draws the row only when
# the bit was read.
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


def _visible(body):
    """The text a reader sees: no tags, no scripts, entities resolved."""
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", body)
    return unescape(re.sub(r"(?s)<[^>]+>", " ", body))


def _seed_pages(ctx, sg):
    """Every seeded page as `(label, html, status)`.

    Real fixture pages first, then documents with one fact removed, drawn by
    the same renderer the route uses. The route pages are the fixture's own
    bytes; the documents are the audit's "render from a row with the value
    gone" shape, and each one proves a phrase the happy path never needs.
    """
    pages = []

    def add(label, response):
        pages.append((label, response.body.decode("utf-8", "replace"),
                      response.status))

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
    pages.append(("document: icon, client table unreadable",
                  ctx.html.render([unreadable], fragment=True), 200))

    # A client quest record whose level is gone: the difficulty bands are this
    # site's arithmetic over the level, so they were not computed.
    quest = copy.deepcopy(ctx.quest.answer(ctx.read_db, 868))
    quest["facts"]["difficulty"] = []
    pages.append(("document: quest, level gone",
                  ctx.html.render(ctx.view.blocks("quest-page", quest)), 200))

    # The report's return is a ratio over a spend. Nothing spent makes it
    # meaningless; a spend with no ratio means the producer never computed it.
    report = sg.plan_fixture.document(ctx.server, ctx.auction,
                                      ctx.server.REPORT_SCRIPT)
    for label, spend in (("document: report, nothing spent", 0),
                         ("document: report, ratio not computed", 2000)):
        document = copy.deepcopy(report)
        document["headline"]["roi"] = None
        document["headline"]["spend_copper"] = spend
        pages.append((label,
                      ctx.html.render(ctx.view.blocks("wow-auction-report/1",
                                                      document)), 200))
    return pages


def _registry_problems(registry):
    """The registry's own shape: four codes, distinct phrases, true fragments."""
    problems = []
    reasons = tuple(getattr(registry, "REASONS", ()))
    phrases = dict(getattr(registry, "PHRASES", {}))
    if reasons != REQUIRED:
        problems.append("registry-shape: the reason set is {}; the closed set is "
                        "{}".format(list(reasons), list(REQUIRED)))
    for code in REQUIRED:
        if code not in phrases:
            problems.append(f"registry-shape: {code!r} has no phrase")
    for code, value in sorted(phrases.items()):
        if not isinstance(value, str) or not value.strip():
            problems.append(f"registry-shape: {code!r} has no phrase")
        elif value != value.strip() or value.endswith("."):
            problems.append("registry-shape: {!r} is {!r}; a phrase is a "
                            "fragment, without padding or a full stop"
                            .format(code, value))
    by_text = collections.defaultdict(list)
    for code, value in phrases.items():
        by_text[str(value).casefold()].append(code)
    for value, codes in sorted(by_text.items()):
        if len(codes) > 1:
            problems.append("registry-shape: {} share the phrase {!r}"
                            .format(", ".join(sorted(codes)), value))
    values = {str(value).casefold() for value in phrases.values()}
    for value in values:
        for label, pattern in UNREGISTERED:
            if pattern.fullmatch(value):
                problems.append("registry-shape: a phrase equals {!r}, which is "
                                "the wording this gate refuses".format(label))
    return problems


def _scan(pages, registry):
    """Per page: the registry phrases it rendered, and any unregistered one."""
    phrases = dict(getattr(registry, "PHRASES", {}))
    ordered = sorted(phrases, key=lambda code: -len(str(phrases[code])))
    seen, problems = [], []
    for label, body, status in pages:
        if status != 200:
            problems.append(f"seed: {label} answered {status}, not 200")
        text = _visible(body)
        counts = collections.Counter()
        for code in ordered:
            value = str(phrases[code])
            if value and value in text:
                counts[code] += text.count(value)
                text = text.replace(value, " ")
        seen.append((label, counts))
        for label_, pattern in UNREGISTERED:
            match = pattern.search(text)
            if match:
                problems.append(
                    "{}: rendered {!r}, which no registry entry owns (an "
                    "absence literal, not a phrase() call)".format(
                        label, match.group(0)))
    return seen, problems


def check(module_dir, fixture):
    """Render the seeds, scan them, and return `(problems, pages, registry)`."""
    sg = _site_gates()
    ctx = sg.load_context(module_dir, fixture)
    registry = sys.modules.get("absence")
    if registry is None:
        return ["seed: the site modules imported no `absence` module"], [], {}, sg, ctx
    problems = _registry_problems(registry)

    calls = collections.Counter()
    real = registry.phrase

    def counting(code):
        calls[code] += 1
        return real(code)

    registry.phrase = counting
    try:
        pages = sg._with_fixture_home(_seed_pages, ctx, sg)
    finally:
        registry.phrase = real

    seen, scan_problems = _scan(pages, registry)
    problems.extend(scan_problems)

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
    return problems, seen, registry, sg, ctx


def _report(problems, seen, registry, as_json):
    phrases = getattr(registry, "PHRASES", {}) if registry else {}
    order = [code for code in getattr(registry, "REASONS", ()) if code in phrases]
    totals = collections.Counter()
    for _, counts in seen:
        totals.update(counts)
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
                          "pages": pages}, indent=1, sort_keys=True))
        return
    verb = "PASS" if not problems else "FAIL"
    print(f"{verb} absence-registry: {len(order)} phrases, "
          f"{len(seen)} seeded pages, {len(problems)} problem(s)")
    if order:
        print("registry")
        for code in order:
            print('  {:<15} "{}"  rendered {} time(s) on {} page(s)'.format(
                code, phrases[code], totals[code],
                sum(1 for _, counts in seen if counts[code])))
    print("seeded pages")
    for label, counts in seen:
        rendered = "; ".join('"{}" ({}) x{}'.format(phrases[code], code,
                                                    counts[code])
                             for code in order if counts[code])
        print(f"  {label:<42} {rendered or 'no absence'}")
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

        def run(copy):
            done = subprocess.run(
                [sys.executable, str(HERE), "--module-dir", str(copy),
                 "--fixture", str(fixture)],
                capture_output=True, text=True, cwd=str(ROOT))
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

        # 2. Two entries with one phrase. The gate must name both codes.
        copy = copy_tree("duplicate")
        _plant(copy / "absence.py",
               '"not_computed": "not computed by this site"',
               '"not_computed": "not applicable"')
        code, output = run(copy)
        failures += _expect(code != 0 and "share the phrase" in output
                            and "not_computed" in output,
                            "a duplicate phrase turns it red", code, output)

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
    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print("PASS self-test: every planted defect failed the gate")
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="One absence vocabulary, every phrase consumed by a page.")
    parser.add_argument("--module-dir", default=str(DEFAULT_MODULE),
                        help=f"the site package (default: {DEFAULT_MODULE})")
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE),
                        help=f"the committed read model (default: {DEFAULT_FIXTURE})")
    parser.add_argument("--self-test", action="store_true",
                        help="plant each defect and require the gate to catch it")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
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
        problems, seen, registry, _sg, _ctx = check(module_dir, fixture)
    except Exception:
        import traceback
        traceback.print_exc()
        return 1
    _report(problems, seen, registry, args.json)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
