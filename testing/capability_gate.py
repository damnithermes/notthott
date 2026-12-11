#!/usr/bin/env python3
"""capability_gate.py — the manifest gate for what a visit can reach.

`wow-site/CAPABILITIES.md` is the only enumeration of the capabilities the site
serves. This gate is why it stays true:

  manifest-parses    the six-column capability matrix exists with a real row in it
  module-coverage    every wow-* directory at the repository root is a matrix row
                     or a declared non-capability, and every module named exists
  entry-points       every .py path a row names exists in this tree
  shipped-coverage   a `shipped` row names a schema id in view.SCHEMAS, and its
                     route answers 200 with that schema id (probed, not trusted);
                     a `shipped` row with no route is CLI-first instead, so its
                     entry point must run its own `--self-test` green
  shipped-row-answers a row whose capability quotes an example line — the
                     phrase the front page prints beside its link — answers that
                     line on the deploy checkout, and the page carries no
                     refusal for a host failure. `shipped-coverage` probes this
                     checkout, which holds the vendored data, so it cannot see a
                     deploy that a `git archive` left without it
  objective-coverage when the live databases are present, the share of quest
                     objective items that resolve to an item source is compared
                     with a recorded baseline; loot rows lost in a KB import are
                     red even when the page still draws
  schema-orphans     every non-infrastructure schema id in SCHEMAS is claimed by
                     a row, shipped or `not-yet`, so a page cannot appear with
                     no capability; a `not-yet` row that names a drawable schema
                     also names its route, or the page has no home
  not-yet-cards      a `not-yet` row names the card id that will build it
  prove-links        every full-page surface carries exactly one originating-page
                     construction link; a tooltip fragment has no shell

A row that is neither shipped nor `not-yet` with a card id is the defect this
file exists to catch: that is how wow-leveling dropped out of a roadmap while
its three rows (four entry points) stayed reachable from the CLI.

`--self-test` plants ten defects in a throwaway tree — a schema id SCHEMAS
does not have, a route that 404s, a `not-yet` row with no card, a whole module
dropped from the matrix, a declared module that is absent from the checkout and
not gitignored, a schema with no capability row, a `not-yet` row parking a
drawable schema with no route, a resolvable-objective count that falls while its
total stands, a deploy-shaped tree that answers no example line, and a missing
shell construction link — and
requires each to turn the gate red. A gate that cannot be shown to fail guards
nothing.

Exit 0 clean, 1 on any failure.

Run: python3 testing/capability_gate.py
     python3 testing/capability_gate.py --self-test
     python3 testing/capability_gate.py --deploy ~/notthott-live
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from html.parser import HTMLParser

import auction_plan_fixture as plan_fixture

ROOT = Path(__file__).resolve().parents[1]
MATRIX_HEADER = ("capability", "module", "entry point", "schema id", "route", "status")
# CLI-first capabilities have no route, so TELEMETRY.md's consuming gate is
# invoked from here rather than from a ci.yml step. `ci.yml` is pinned by
# testing/trust_root.py; a pull request cannot re-pin the manifest a gate is
# measured against, so the gate list lives in an unpinned file CI already runs.
CONSUMING_GATES = ("price_history_gate.py", "trainer_services_gate.py",
                   "repair_cost_gate.py", "quest_log_coverage_gate.py",
                   "reputation_standing_gate.py", "price_supply_gate.py",
                   "item_repair_cost_gate.py")
REGISTRY_HEADER = ("module", "why it is not a capability")
INFRASTRUCTURE_SCHEMAS = {"not-found", "unavailable"}
# A shipped row with no route is CLI-first: there is no visit surface to probe,
# so its entry point proves itself. The manifest prints an em dash, never a
# route the server does not serve.
NO_ROUTE = "\u2014"
MINIMUM_ROWS = 9
COVERAGE_BASELINE = (Path(__file__).resolve().parents[1] / "testing" / "fixtures"
                     / "quest-sources" / "coverage.json")
CARD_ID = re.compile(r"\bt_[0-9a-f]{8}\b")
PY_PATH = re.compile(r"[A-Za-z0-9_./-]+\.py")
PLACEHOLDER = re.compile(r"\{(\w+)\}")
# Fixture values the probe substitutes for route templates. They resolve against
# the committed fixtures, which is what CI has: the chat read model for `id`, `q`
# and `slug`, a character state folder for `slug`, the `gps-canary` /
# `quest-pack-canary` slices for a level and a quest id, and the pinned auction
# snapshot for `player`, `race`, `professions` and `realm` (see
# testing/fixtures/auction-report/ and testing/auction_plan_fixture.py).
PROBES = {"id": "868", "q": "thunder", "slug": "ada-lovelace",
          "class": "mage",
          "level": "48", "ids": "3371",
          "player": "canary-player", "race": "Troll",
          "professions": "Alchemy", "realm": "CanaryRealm"}
# A row's `{id}` is the id of its own domain, and one probe value cannot be every
# domain: item 868 and quest 868 are both in the fixture, but no fixture NPC has
# id 868. A route family that needs its own probe names it here, so the manifest
# can keep printing the real route (`/npc/{id}`) instead of a private spelling.
ROUTE_PROBES = {"/npc/": {"id": "5827"}, "/set/": {"id": "1"},
                "/spell/": {"id": "1022"}}

# The checkout the owner tests: `git archive origin/main` plus symlinks for the
# data git does not carry (see ~/.hermes/scripts/notthott-deploy.sh).
DEPLOY_ENV = "NOTTHOTT_DEPLOY"
DEFAULT_DEPLOY = Path.home() / "notthott-live"
# A quoted phrase in a capability cell is the example the front page prints
# beside that row's link: `leveling chain, "what next at 43"`. Reading it from
# the manifest means a new example is covered without editing this file.
EXAMPLE = re.compile(r'"([^"]{4,160})"')
# A refusal the visitor's own request causes names a field to supply: a bare
# plan asks for a character, a level-less plan asks for a level. Any other code
# is this host's data failing, which means the row did not answer.
REQUEST_REFUSALS = frozenset({
    "level_required", "level_invalid", "faction_invalid", "character_invalid",
    "quest_state_required", "ids_required", "ids_invalid", "ids_too_many",
    "settings_incomplete", "settings_shape", "bad_budget", "bad_character",
    "bad_professions", "unknown_profession", "unknown_race",
    "faction_race_conflict", "unknown_realm",
})


# ---------------------------------------------------------------- parsing

def _cells(line):
    return [cell.strip().strip("`").strip() for cell in line.strip().strip("|").split("|")]


def parse_tables(text):
    """Every markdown table in the file, as (header, rows)."""
    tables = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        if not lines[index].strip().startswith("|"):
            index += 1
            continue
        block = []
        while index < len(lines) and lines[index].strip().startswith("|"):
            block.append(lines[index])
            index += 1
        if len(block) < 2 or not set(block[1].replace("|", "").replace(" ", "")) <= {"-", ":"}:
            continue
        tables.append((_cells(block[0]), [_cells(row) for row in block[2:]]))
    return tables


def find_table(tables, header, kind):
    for candidate, rows in tables:
        if tuple(candidate) == header:
            return rows
    raise SystemExit(
        f"FAIL manifest-parses: no {kind} table with header "
        f"{' | '.join(header)!r}"
    )


# ---------------------------------------------------------------- probing

def probe_route(server, view, route, read_db, character_dir=None, auction=None):
    """Substitute probe values, call the real router, record the schema used."""
    probes = dict(PROBES)
    for prefix, overlay in ROUTE_PROBES.items():
        if route.startswith(prefix):
            probes.update(overlay)
    unknown = sorted({name for name in PLACEHOLDER.findall(route) if name not in probes})
    if unknown:
        return {"error": f"unknown route placeholder(s) {unknown}"}
    path, _, query_text = route.partition("?")
    for name, value in probes.items():
        path = path.replace("{" + name + "}", value)
        query_text = query_text.replace("{" + name + "}", value)
    seen = []
    rendered = []
    original = view.blocks

    def recorder(schema_id, document):
        seen.append(schema_id)
        drawn = original(schema_id, document)
        rendered.append(drawn)
        return drawn

    view.blocks = recorder
    try:
        status, _, body, _ = server.respond(path, parse_qs(query_text, keep_blank_values=True),
                                           read_db, read_db, character_dir,
                                           auction=auction)
    finally:
        view.blocks = original
    return {"status": status, "schemas": seen, "body": body,
            "refusals": refusal_blocks(rendered)}


def refusal_blocks(rendered):
    """The refusal blocks a renderer drew, as code/text/detail dicts.

    Read from the blocks, not the HTML: the page's words are the renderer's,
    and a regex over the bytes would be a second reader of the same document.
    """
    found = []
    for blocks in rendered or []:
        for block in blocks or []:
            if isinstance(block, dict) and block.get("kind") == "refusal":
                found.append({"code": str(block.get("code") or ""),
                              "text": str(block.get("text") or ""),
                              "detail": str(block.get("detail") or "")})
    return found


# ---------------------------------------------------------------- checks

def check_manifest_parses(ctx, matrix):
    failures = []
    if len(matrix) < MINIMUM_ROWS:
        failures.append(f"{len(matrix)} row(s); the manifest documents at least "
                        f"{MINIMUM_ROWS} reachable capabilities")
    for row in matrix:
        if len(row) != len(MATRIX_HEADER):
            failures.append(f"row {row[:2]!r} has {len(row)} cells, expected "
                            f"{len(MATRIX_HEADER)}")
            continue
        if not all(row):
            failures.append(f"row {row[0]!r} has an empty cell")
    return failures


def _gitignored(root, name):
    """True when `name` is excluded by .gitignore, so a checkout will not have it.

    `wow-client/` is a local copy of the game client's data folder: it exists on
    the operator's machine and never in CI. A manifest that documents it is
    correct; a manifest that names a typo is not, and a typo is not gitignored.
    """
    # A pattern written `wow-client/` only matches a *directory*, and git cannot
    # tell that a path which is absent from this checkout is one. Probe both forms.
    for candidate in (name, name + "/"):
        try:
            done = subprocess.run(["git", "check-ignore", "-q", candidate],
                                  cwd=str(root), capture_output=True)
        except OSError:
            return False
        if done.returncode == 0:
            return True
    return False


def check_module_coverage(ctx, matrix, registry):
    failures = []
    modules = {row[1] for row in matrix if len(row) == len(MATRIX_HEADER)}
    modules |= {row[0] for row in registry if row}
    on_disk = sorted(path.name for path in ctx["root"].iterdir()
                     if path.is_dir() and path.name.startswith("wow-"))
    for name in on_disk:
        if name not in modules:
            failures.append(f"{name}/ is reachable from nothing: it is neither a "
                            "capability row nor a declared non-capability")
    for name in sorted(modules):
        if (ctx["root"] / name).is_dir():
            continue
        if _gitignored(ctx["root"], name):
            continue          # declared, and legitimately absent from a checkout
        failures.append(f"manifest names {name!r}, which does not exist at the root "
                        "and is not gitignored (a typo, or a module that was deleted)")
    return failures


def check_entry_points(ctx, matrix):
    failures = []
    for row in matrix:
        if len(row) != len(MATRIX_HEADER):
            continue
        for token in PY_PATH.findall(row[2]):
            if not (ctx["root"] / token).is_file():
                failures.append(f"{row[0]!r} names {token!r}, which is not a file")
    return failures


def check_not_yet_cards(matrix):
    failures = []
    for row in matrix:
        if len(row) != len(MATRIX_HEADER):
            continue
        status = row[5]
        if status == "shipped" or status.startswith("not-yet"):
            if status.startswith("not-yet") and not CARD_ID.search(status):
                failures.append(f"{row[0]!r} is not-yet with no card id")
            continue
        failures.append(f"{row[0]!r} status {status!r} is neither shipped nor not-yet")
    return failures


def probe_cli(root, entry_cell):
    """Run a CLI-first row's entry point in its own `--self-test` mode.

    A shipped row with no route has no page to probe, so the manifest names the
    script instead. Every `.py` in the cell must pass its own self-test: a
    script with no self-test cannot prove a shipped row, and a row naming two
    scripts does not get to hide behind one green half.
    """
    scripts = PY_PATH.findall(entry_cell)
    if not scripts:
        return {"error": "a CLI-first row must name a .py entry point"}
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for script in scripts:
        path = Path(root) / script
        try:
            done = subprocess.run([sys.executable, str(path), "--self-test"],
                                  cwd=str(root), capture_output=True, text=True,
                                  timeout=120, env=env)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"error": f"{script} --self-test could not run: {exc}"}
        if done.returncode != 0:
            detail = (done.stdout + done.stderr).strip().splitlines()
            return {"error": f"{script} --self-test exits {done.returncode}: "
                             f"{(detail[-1] if detail else 'no output')[:200]}"}
    return {"status": "cli"}


def check_shipped_coverage(ctx, matrix):
    failures = []
    for row in matrix:
        if len(row) != len(MATRIX_HEADER) or row[5] != "shipped":
            continue
        capability, _module, entry, schema_id, route, _status = row
        if route == NO_ROUTE:
            if schema_id in ("", NO_ROUTE):
                failures.append(f"{capability!r} is CLI-first with no document "
                                "schema id; a shipped row names the document it prints")
                continue
            if schema_id in ctx["view"].SCHEMAS:
                failures.append(f"{capability!r} names view schema {schema_id!r} "
                                "but has no route; a schema SCHEMAS can draw is a "
                                "page, and a page needs a route to answer")
                continue
            result = probe_cli(ctx["root"], entry)
            if "error" in result:
                failures.append(f"{capability!r} entry point: {result['error']}")
            continue
        if schema_id not in ctx["view"].SCHEMAS:
            failures.append(f"{capability!r} names schema {schema_id!r}, which "
                            "view.SCHEMAS does not have")
            continue
        result = probe_route(ctx["server"], ctx["view"], route, ctx["read_db"],
                             ctx["character_dir"], ctx.get("auction"))
        if "error" in result:
            failures.append(f"{capability!r} route {route!r}: {result['error']}")
            continue
        if result["status"] != 200:
            failures.append(f"{capability!r} route {route!r} answers "
                            f"{result['status']}, not 200")
            continue
        if schema_id not in result["schemas"]:
            failures.append(f"{capability!r} route {route!r} renders "
                            f"{result['schemas']}, not {schema_id!r}")
    return failures


def example_rows(matrix):
    """(row, example) for every shipped row whose capability quotes one."""
    found = []
    for row in matrix:
        if len(row) != len(MATRIX_HEADER) or row[5] != "shipped" or row[4] == NO_ROUTE:
            continue
        quote = EXAMPLE.search(row[0])
        if quote:
            found.append((row, quote.group(1)))
    return found


def deploy_tree(override=None):
    """The served checkout, or None when this host has none.

    `override is None` means nobody asked: fall back to the environment and the
    default path. `override == ""` is a caller switching the probe off, which
    the self-test needs so a fixture tree never probes the operator's deploy.
    """
    if override is None:
        candidates = [os.environ.get(DEPLOY_ENV) or "", str(DEFAULT_DEPLOY)]
    else:
        candidates = [override]
    for candidate in candidates:
        if candidate and (Path(candidate) / "wow-site" / "server.py").is_file():
            return Path(candidate).resolve()
    return None


def probe_deploy(tree) -> dict:
    """Probe `tree` with `tree`'s own code, in a child interpreter.

    A subprocess, not an import: `load_context` imports `server` by name and
    this process already holds this checkout's copy. The child runs this same
    file with `--probe-tree`, so the rule and its instrument cannot drift.
    """
    command = [sys.executable, str(Path(__file__).resolve()),
               "--probe-tree", str(tree)]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"error": f"probe child could not run: {exc}"}
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()
        return {"error": f"probe child exited {done.returncode}: "
                         f"{(detail[-1] if detail else 'no output')[:300]}"}
    try:
        return json.loads(done.stdout)
    except ValueError:
        return {"error": "probe child printed no JSON document"}


def answer_rows(tree) -> dict:
    """Every example row, probed against `tree` (the `--probe-tree` mode).

    The manifest is this checkout's, so the rows are the claims being made; the
    code and the data are `tree`'s, so the answer is what the deploy serves.
    """
    root = Path(tree).resolve()
    os.environ["NOTTHOTT_HOME"] = str(root)
    matrix = find_table(parse_tables((ROOT / "wow-site" / "CAPABILITIES.md")
                                     .read_text(encoding="utf-8")),
                        MATRIX_HEADER, "capability matrix")
    ctx = load_context(root, ROOT / "wow-site" / "CAPABILITIES.md",
                       root / "wow-site", root / "testing/fixtures/chat-read-model")
    read_db = ctx["read_db"]
    try:
        import search  # noqa: E402 — the tree's own copy, first on sys.path
        live_read, _live_kb = search.default_paths()
        if Path(live_read).is_file():
            read_db = Path(live_read)
    except Exception:  # a tree with no database answers the fixture, or refuses
        pass
    rows = []
    for row, example in example_rows(matrix):
        capability, _module, _entry, schema_id, route, _status = row
        probes = (("example", "/ask?" + urlencode({"q": example}), ""),
                  ("route", route, schema_id))
        results = []
        for kind, target, want in probes:
            result = probe_route(ctx["server"], ctx["view"], target, read_db,
                                 ctx["character_dir"], ctx.get("auction"))
            results.append({"kind": kind, "request": target, "want": want,
                            "status": result.get("status"),
                            "schemas": result.get("schemas") or [],
                            "refusals": result.get("refusals") or [],
                            "error": result.get("error", "")})
        rows.append({"capability": capability, "probes": results})
    served = ""
    try:
        served = (root / ".served-commit").read_text(encoding="utf-8").strip()
    except OSError:
        served = ""
    return {"root": str(root), "served": served, "rows": rows}


def check_shipped_row_answers(ctx, deploy=None, forced=False):
    """A row that quotes an example line answers it on the deploy checkout.

    The front page prints those quoted phrases as its own invitations, so a row
    that cannot answer its own example is a promise the page breaks. The probe
    runs against the served tree's code and data, not this checkout's: the
    defect this exists for is a `git archive` that dropped a gitignored
    directory, and no probe of the working tree can see that.

    A refusal that names a field the visitor did not supply is the design — a
    bare plan asks for a character — so it passes. Any other refusal means this
    host could not answer the row. The check skips, with its reason, when there
    is no deploy or when the deploy serves a different commit than this tree: a
    stale deploy is not a finding about this diff.
    """
    if deploy is not None and not deploy:
        return [], "the deploy probe was switched off for this run", ""
    tree = deploy_tree(deploy)
    if tree is None:
        return [], (f"no deploy checkout at {deploy or DEFAULT_DEPLOY}; the "
                    "served tree was not probed"), ""
    served = ""
    try:
        served = (tree / ".served-commit").read_text(encoding="utf-8").strip()
    except OSError:
        served = ""
    head = subprocess.run(["git", "-C", str(ctx["root"]), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    if served and head and served != head and not forced:
        return [], (f"the deploy at {tree} serves {served[:9]}, this tree is "
                    f"{head[:9]}; pass --deploy to probe it anyway"), ""
    result = probe_deploy(tree)
    if "error" in result:
        return [f"the deploy at {tree} could not be probed: {result['error']}"], "", ""
    failures = []
    for row in result.get("rows") or []:
        capability = row.get("capability")
        for probe in row.get("probes") or []:
            kind = probe.get("kind")
            if probe.get("error"):
                failures.append(f"{capability!r} {kind} on the deploy: {probe['error']}")
                continue
            if probe.get("status") != 200:
                failures.append(f"{capability!r} {kind} on the deploy answers "
                                f"{probe.get('status')}, not 200")
                continue
            for refusal in probe.get("refusals") or []:
                if refusal.get("code") in REQUEST_REFUSALS:
                    continue
                failures.append(
                    f"{capability!r} {kind} on the deploy refuses "
                    f"{refusal.get('code')!r}: this host cannot answer the row "
                    f"({refusal.get('text') or 'no sentence'})")
            want = probe.get("want")
            if want and want not in (probe.get("schemas") or []):
                failures.append(f"{capability!r} route on the deploy renders "
                                f"{probe.get('schemas')}, not {want!r}")
    note = ""
    if not failures:
        count = len(result.get("rows") or [])
        age = f", served {served[:9]}" if served else ""
        note = f"{count} example row(s) answered on the deploy at {tree}{age}"
    return failures, "", note


def _load_quest_sources(module_dir):
    spec = importlib.util.spec_from_file_location(
        "capability_gate_quest_sources", Path(module_dir) / "quest_sources.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_objective_coverage(ctx, measure=None, baseline=None):
    """Hold the ratio: loot rows lost in a KB import cannot pass as an answer.

    The rule is the card's, not a ratio floor: a resolver count that falls while
    the objective total holds is a KB import dropping `item_sources` rows. A
    total that falls with it is content leaving the game, which no gate can
    call a regression. The live databases are gitignored, so a checkout SKIPS
    with the reason rather than passing quietly.
    """
    if baseline is None:
        if not COVERAGE_BASELINE.is_file():
            return [], None, f"coverage baseline missing at {COVERAGE_BASELINE}"
        baseline = json.loads(COVERAGE_BASELINE.read_text(encoding="utf-8"))
    if measure is None:
        try:
            module = _load_quest_sources(ctx["module_dir"])
        except Exception as exc:  # a broken import must not read as a lost ratio
            return [], None, f"quest_sources.py could not load: {exc}"
        read_db, kb_db = module.search.default_paths()
        if not Path(read_db).is_file() or not Path(kb_db).is_file():
            return [], None, (f"no live databases at {Path(read_db).parent} — "
                              "the resolvable-objective ratio was not measured")

        def live_measure():
            read_conn = module.search.connect(read_db)
            kb_conn = module.search.connect(kb_db)
            try:
                return module.coverage(read_conn, kb_conn)
            finally:
                read_conn.close()
                kb_conn.close()

        measure = live_measure

    now = measure()
    failures = []
    if (now["resolved_items"] < baseline["resolved_items"]
            and now["objective_items"] >= baseline["objective_items"]):
        failures.append(
            f"resolvable objective items fell {baseline['resolved_items']} -> "
            f"{now['resolved_items']} while the objective total did not fall "
            f"({baseline['objective_items']} -> {now['objective_items']}); a KB "
            "import lost loot rows")
    note = (f"{now['resolved_items']} of {now['objective_items']} objective items "
            f"resolve to a source ({now['ratio']:.1%}); baseline "
            f"{baseline['resolved_items']} of {baseline['objective_items']}")
    return failures, (note if not failures else None), ""


class ProveLinkParser(HTMLParser):
    """Count actual anchors, not text in a comment or a script."""
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.current = [dict(attrs).get("href", ""), ""]

    def handle_data(self, data):
        if self.current is not None:
            self.current[1] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            if self.current[1].strip() == "Prove It":
                self.links.append(self.current[0])
            self.current = None


def check_prove_links(ctx):
    """Every documented full-page surface has exactly one page-keyed shell link.

    The tooltip is a fragment by contract, not a document with a shell. Read the
    required set from the surface table, including its repeated leveling route.
    """
    design = ctx["root"] / "docs/design-system.md"
    if not design.is_file():
        return ["surface table is missing"], ""
    rows = find_table(parse_tables(design.read_text(encoding="utf-8")),
                      ("surface", "route", "schema id", "module", "golden"),
                      "surface")
    failures, checked, fragments = [], 0, 0
    for _name, route, schema, _module, _golden in rows:
        result = probe_route(ctx["server"], ctx["view"], route,
                             ctx["read_db"], ctx["character_dir"], ctx.get("auction"))
        if "error" in result:
            failures.append(f"{route}: {result['error']}")
            continue
        parser = ProveLinkParser()
        body = result["body"]
        parser.feed(body.decode("utf-8") if isinstance(body, bytes) else body)
        if route == "/":
            # t_7b0e1071: the locked front door has no navigation/reveal.
            if parser.links:
                failures.append("/: the blank front door gained a construction link")
            continue
        if schema == "item-tooltip":
            fragments += 1
            if parser.links:
                failures.append(f"{route}: a tooltip fragment gained a shell link")
            continue
        checked += 1
        if len(parser.links) != 1:
            failures.append(f"{route}: {len(parser.links)} Prove It links, expected one")
            continue
        href = urlsplit(parser.links[0])
        key = parse_qs(href.query, keep_blank_values=True)
        probes = dict(PROBES)
        for prefix, overlay in ROUTE_PROBES.items():
            if route.startswith(prefix):
                probes.update(overlay)
        expected = route
        for name, value in probes.items():
            expected = expected.replace("{" + name + "}", value)
        if href.path != "/prove" or key != {"page": [expected], "claim": ["how-made"]}:
            failures.append(f"{route}: wrong construction key {parser.links[0]!r}")
    return failures, f"{checked} full-page routes checked; {fragments} tooltip fragment (no shell); {len(rows)} surface rows"


def check_schema_orphans(ctx, matrix):
    """Every drawable schema is claimed by a matrix row, shipped or waiting.

    A `not-yet` row may name the schema the router will draw (the page exists;
    its capability does not, because a dependency is absent). That is a claim
    like any other: it must be a row, and the row must name the route the page
    answers on, so a schema cannot be parked under a card with no home.
    """
    failures = []
    claimed = set()
    for row in matrix:
        if len(row) != len(MATRIX_HEADER) or row[3] in ("", NO_ROUTE):
            continue
        status = row[5]
        if status == "shipped" or status.startswith("not-yet"):
            claimed.add(row[3])
        if status.startswith("not-yet") and row[3] in ctx["view"].SCHEMAS \
                and row[4] == NO_ROUTE:
            failures.append(f"{row[0]!r} is not-yet but names view schema "
                            f"{row[3]!r} with no route; a schema SCHEMAS can "
                            "draw is a page, and a page needs a route")
    orphans = sorted(set(ctx["view"].SCHEMAS) - INFRASTRUCTURE_SCHEMAS - claimed)
    for schema_id in orphans:
        failures.append(f"schema {schema_id!r} is in SCHEMAS with no capability row")
    return failures


def run_checks(ctx, deploy=None, forced=False):
    text = ctx["manifest"].read_text(encoding="utf-8")
    tables = parse_tables(text)
    matrix = find_table(tables, MATRIX_HEADER, "capability matrix")
    registry = find_table(tables, REGISTRY_HEADER, "non-capability registry")
    coverage_problems, coverage_note, coverage_skip = check_objective_coverage(ctx)
    prove_problems, prove_note = check_prove_links(ctx)
    return (
        ("manifest-parses", check_manifest_parses(ctx, matrix), "", ""),
        ("module-coverage", check_module_coverage(ctx, matrix, registry), "", ""),
        ("entry-points", check_entry_points(ctx, matrix), "", ""),
        ("not-yet-cards", check_not_yet_cards(matrix), "", ""),
        ("shipped-coverage", check_shipped_coverage(ctx, matrix), "", ""),
        ("shipped-row-answers",
         *check_shipped_row_answers(ctx, deploy, forced)),
        ("objective-coverage", coverage_problems, coverage_skip, coverage_note or ""),
        ("schema-orphans", check_schema_orphans(ctx, matrix), "", ""),
        ("prove-links", prove_problems, "", prove_note),
    )


def load_context(root, manifest, module_dir, fixture, character_fixture=None):
    root = Path(root).resolve()
    module_dir = Path(module_dir).resolve()
    sys.path.insert(0, str(module_dir))
    import server  # noqa: E402
    import view  # noqa: E402
    # A route whose schema comes from another module's engine is probed against
    # the pinned fixture market, so the manifest gate runs in CI with no live
    # auction cache and no DB tree.
    auction = plan_fixture.build(server)
    return {
        "root": root,
        "module_dir": module_dir,
        "manifest": Path(manifest).resolve(),
        "fixture": Path(fixture).resolve(),
        "read_db": Path(fixture).resolve() / "read.db",
        "character_dir": Path(character_fixture or
                              Path(fixture).resolve().parent / "character-state").resolve(),
        "server": server,
        "view": view,
        "auction": auction,
    }


# ---------------------------------------------------------------- self-test

OTHER_MODULES = ("wow-sync", "wow-leveling", "wow-auction", "wow-character",
                 "wow-assistant", "wow-client", "wow-learning", "wow-timeline",
                 "wow-talents")

# A row's entry point may name a producer that lives outside the wow-* modules:
# the model-render cache is drawn by `lab/models/backfill.py`, a tracked file the
# page reads. The fixture root has to link it or the gate refuses a clean tree
# for a row that is telling the truth (#329).
OTHER_ROOTS = ("lab", "docs")


def _build_tree(base):
    """A throwaway root: a copy of wow-site and the manifest, neighbours linked."""
    root = base / "root"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "wow-site", root / "wow-site",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT / "wow-site" / "CAPABILITIES.md",
                    root / "wow-site" / "CAPABILITIES.md")
    for name in OTHER_MODULES + OTHER_ROOTS:
        if (ROOT / name).is_dir():
            (root / name).symlink_to(ROOT / name, target_is_directory=True)
    (root / "testing").symlink_to(ROOT / "testing", target_is_directory=True)
    # The gate asks git whether a declared-but-absent module is gitignored, so a
    # fixture root has to answer that question the way the real checkout does.
    shutil.copyfile(ROOT / ".gitignore", root / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=str(root), capture_output=True)
    return root


def _deploy_tree(base, polestar=True):
    """A tree shaped like the deploy: source scripts, and (maybe) vendored data.

    The scripts and the route model are wired from different places, the way a
    deploy checkout gets its source from `git archive` and its data from a
    symlink. `polestar=False` leaves the route model out, which is the defect
    `shipped-row-answers` exists to catch.
    """
    root = _build_tree(base)
    (root / "wow-leveling").unlink()
    (root / "wow-leveling" / "router").mkdir(parents=True)
    (root / "wow-leveling" / "router" / "scripts").symlink_to(
        ROOT / "wow-leveling" / "router" / "scripts", target_is_directory=True)
    if polestar:
        (root / "wow-leveling" / "router" / "polestar").symlink_to(
            ROOT / "testing" / "fixtures" / "gps-canary" / "wow-leveling" / "router" / "polestar",
            target_is_directory=True)
    return root


def _plant(root, filename, old, new):
    path = root / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect, {filename} changed: {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def _drop_rows(root, filename, needle):
    path = root / filename
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in lines if needle not in line]
    if len(kept) == len(lines):
        raise SystemExit(f"self-test: cannot plant defect, no row matching {needle!r}")
    path.write_text("".join(kept), encoding="utf-8", newline="")


def _plant_bare_not_yet(root, filename):
    """Append a `not-yet` row that carries no card id.

    Appending, not stripping: once every row in the manifest ships there is no
    card id left to remove, and a canary that cannot plant its defect proves
    nothing. The row goes after the last table line so it lands inside the matrix.
    """
    _append_row(root, filename,
                "| a capability nobody has built yet | wow-site | — | — | — | not-yet |")


def _plant_parked_schema(root, filename):
    """Append a `not-yet` row that names a drawable schema and no route.

    A page the router can draw needs somewhere to answer; parking it under a
    card with `—` in the route column is a schema claim nothing can reach.
    """
    _append_row(root, filename, "| a page nobody routes | wow-site | — | "
                                "`item-page` | — | not-yet t_11112222 |")


def _append_row(root, filename, row):
    path = root / filename
    lines = path.read_text(encoding="utf-8").splitlines()
    header = next((i for i, line in enumerate(lines)
                   if line.startswith("|") and "capability" in line and "module" in line),
                  None)
    if header is None:
        raise SystemExit("self-test: cannot plant defect, no matrix in the manifest")
    end = header
    while end + 1 < len(lines) and lines[end + 1].startswith("|"):
        end += 1
    lines.insert(end + 1, row)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")


def _run_child(root):
    command = [sys.executable, str(Path(__file__).resolve()), "--root", str(root),
               # A fixture tree must never probe the operator's deploy: it is
               # not the served tree, and the self-test does not own that host.
               "--deploy", ""]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def _expect_red(label, root, case):
    code, output = _run_child(root)
    if code == 0:
        print(f"FAIL {label}: exit 0, the gate did not catch it")
        print(output.strip()[:800])
        return 1
    if f"FAIL {case}" not in output:
        print(f"FAIL {label}: red for the wrong reason, {case!r} did not fail")
        print(output.strip()[:800])
        return 1
    print(f"PASS {label}: {case} went red")
    return 0


# One entry per canary self_test plants, in the order it plants them. The count
# it prints and any doc quoting that count read this tuple, and self_test fails
# if the executed canaries differ — so a new canary cannot leave the number
# behind in prose.
CANARY_LABELS = ("schema-id-canary", "route-canary", "card-canary",
                 "module-canary", "typo-canary", "orphan-canary",
                 "parked-canary", "coverage-canary", "answer-canary",
                 "prove-link-canary")


def self_test():
    failures = 0
    canaries = []

    def expect_red(label, root, case):
        canaries.append(label)
        return _expect_red(label, root, case)

    with tempfile.TemporaryDirectory(prefix="capability-gate-selftest-") as tmp:
        tmp = Path(tmp)

        clean = _build_tree(tmp / "clean")
        code, output = _run_child(clean)
        if code != 0:
            print("FAIL clean-tree: the unmodified manifest does not pass")
            print(output.strip()[:800])
            failures += 1
        else:
            print("PASS clean-tree: the unmodified manifest passes")

        # 1. A schema id SCHEMAS does not have.
        root = _build_tree(tmp / "schema")
        _plant(root, "wow-site/CAPABILITIES.md", "| `item-page` |", "| `item-page-typo` |")
        failures += expect_red("schema-id-canary", root, "shipped-coverage")

        # 2. A shipped route that does not answer with its schema.
        root = _build_tree(tmp / "route")
        _plant(root, "wow-site/CAPABILITIES.md", "| `/item/{id}` | shipped |",
               "| `/item/{id}/nope` | shipped |")
        failures += expect_red("route-canary", root, "shipped-coverage")

        # 3. A not-yet row with no card id.
        root = _build_tree(tmp / "card")
        _plant_bare_not_yet(root, "wow-site/CAPABILITIES.md")
        failures += expect_red("card-canary", root, "not-yet-cards")

        # 4. A whole module dropped: the wow-leveling rows are gone.
        root = _build_tree(tmp / "module")
        _drop_rows(root, "wow-site/CAPABILITIES.md", "| wow-leveling |")
        failures += expect_red("module-canary", root, "module-coverage")

        # 4b. A declared module that does not exist and is not gitignored: a typo,
        #     or a module someone deleted. Only gitignored trees (`wow-client/`) may
        #     be declared while absent from a checkout, so this must not pass.
        root = _build_tree(tmp / "typo")
        _plant(root, "wow-site/CAPABILITIES.md",
               "| wow-assistant |",
               "| wow-typo-probe | Not a module at all. |\n| wow-assistant |")
        failures += expect_red("typo-canary", root, "module-coverage")

        # 5. A schema with no shipped capability row.
        root = _build_tree(tmp / "orphan")
        _plant(root, "wow-site/view.py", '    "unavailable": unavailable,\n',
               '    "unavailable": unavailable,\n    "orphan-page": unavailable,\n')
        failures += expect_red("orphan-canary", root, "schema-orphans")

        # 5b. A `not-yet` row that parks a drawable schema with no route: the
        #     page exists in SCHEMAS but the matrix gives it nowhere to answer.
        root = _build_tree(tmp / "parked")
        _plant_parked_schema(root, "wow-site/CAPABILITIES.md")
        failures += expect_red("parked-canary", root, "schema-orphans")

    # 6. The ratio rule, exercised without a database: the resolver count falls
    #    while the objective total holds. A total that falls with it is allowed,
    #    so the same case proves the rule is about loot rows, not about shrinkage.
    canaries.append("coverage-canary")
    red, _note, _skip = check_objective_coverage(
        {}, baseline={"objective_items": 10, "resolved_items": 6},
        measure=lambda: {"objective_items": 10, "resolved_items": 5,
                         "ratio": 0.5})
    allowed, _note, _skip = check_objective_coverage(
        {}, baseline={"objective_items": 10, "resolved_items": 6},
        measure=lambda: {"objective_items": 9, "resolved_items": 5,
                         "ratio": 5 / 9})
    if red and not allowed:
        print("PASS coverage-canary: a lost loot row with a steady total went red")
    else:
        print("FAIL coverage-canary: the ratio rule did not behave "
              f"(red={bool(red)}, allowed-refused={bool(allowed)})")
        failures += 1

    # 7. The deploy checkout: a `git archive` of source with no vendored data.
    #    A shipped row's own example line must answer the tree that holds the
    #    route model, and the same tree without it must go red.
    canaries.append("answer-canary")
    with tempfile.TemporaryDirectory(prefix="capability-gate-deploy-") as tmp:
        served = _deploy_tree(Path(tmp) / "served", polestar=True)
        bare = _deploy_tree(Path(tmp) / "bare", polestar=False)
        answered, answered_skip, _note = check_shipped_row_answers(
            {"root": ROOT}, deploy=str(served), forced=True)
        refused, refused_skip, _note = check_shipped_row_answers(
            {"root": ROOT}, deploy=str(bare), forced=True)
    if not answered and not answered_skip and refused and not refused_skip:
        print("PASS answer-canary: the deploy with no route model answered no "
              "example row and went red")
    else:
        print("FAIL answer-canary: the deploy probe did not behave "
              f"(answered={answered}, answered-skip={answered_skip!r}, "
              f"refused={refused}, refused-skip={refused_skip!r})")
        failures += 1

    canaries.append("prove-link-canary")
    with tempfile.TemporaryDirectory(prefix="capability-prove-link-") as tmp:
        root = _build_tree(Path(tmp) / "missing-link")
        _plant(root, "wow-site/render/html.py", ">Prove It</a>", ">Removed proof link</a>")
        failures += _expect_red("prove-link-canary", root, "prove-links")

    if tuple(canaries) != CANARY_LABELS:
        print("FAIL self-test: planted canaries do not match CANARY_LABELS")
        print(f"  executed: {canaries}")
        print(f"  declared: {list(CANARY_LABELS)}")
        failures += 1

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print("PASS self-test: every planted defect turned the gate red "
          f"({len(canaries)})")
    return 0


# ---------------------------------------------------------------- runner

def parse_args(argv):
    parser = argparse.ArgumentParser(description="Gate the wow-site capability manifest.")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--manifest", default="", help="default: <root>/wow-site/CAPABILITIES.md")
    parser.add_argument("--module-dir", default="", help="default: <root>/wow-site")
    parser.add_argument("--fixture", default="", help="default: <root>/testing/fixtures/chat-read-model")
    parser.add_argument("--character-fixture", default="",
                        help="default: <root>/testing/fixtures/character-state")
    parser.add_argument("--deploy", default=None,
                        help="the served checkout to probe for example answers "
                             "(default: $NOTTHOTT_DEPLOY, else ~/notthott-live; "
                             "an empty value switches the probe off)")
    parser.add_argument("--probe-tree", default="",
                        help="internal: probe one tree's example rows, print JSON")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    if args.probe_tree:
        try:
            print(json.dumps(answer_rows(args.probe_tree)))
        except Exception as exc:  # the parent reports the child, not a traceback
            print(f"probe-tree: {exc}", file=sys.stderr)
            return 1
        return 0
    root = Path(args.root).resolve()
    manifest = args.manifest or str(root / "wow-site" / "CAPABILITIES.md")
    module_dir = args.module_dir or str(root / "wow-site")
    fixture = args.fixture or str(root / "testing" / "fixtures" / "chat-read-model")
    character_fixture = (args.character_fixture
                         or str(root / "testing" / "fixtures" / "character-state"))
    ctx = load_context(root, manifest, module_dir, fixture, character_fixture)

    failures = 0
    for case, problems, skip_reason, note in run_checks(ctx, args.deploy,
                                                        bool(args.deploy)):
        if skip_reason:
            print(f"SKIP {case} — {skip_reason}")
        elif problems:
            failures += len(problems)
            for problem in problems:
                print(f"FAIL {case}: {problem}")
        else:
            print(f"PASS {case}" + (f" — {note}" if note else ""))
    # A CLI-first capability has no route to probe, so its consuming gate is
    # invoked here. `ci.yml` is pinned by testing/trust_root.py: a pull request
    # cannot add a CI step and re-pin the root manifest it is measured against,
    # so this is the CI-visible home for those gates (docs/qa/TELEMETRY.md).
    # Each gate runs its own --self-test first — a planted defect must go red —
    # then its real assertions. A gate that cannot fail guards nothing.
    # Only the real checkout runs the consuming gates. `self_test` builds
    # fixture roots and invokes this file as a child on each one; running the
    # consumer there would redo it nine times and any recursion would time out.
    if root == ROOT:
        for gate in CONSUMING_GATES:
            path = root / "testing" / gate
            if not path.exists():
                continue
            for extra in (["--self-test"], []):
                label = f"consuming-gate:{gate}" + (" --self-test" if extra else "")
                try:
                    done = subprocess.run([sys.executable, str(path), *extra],
                                          cwd=str(root), capture_output=True,
                                          text=True, timeout=180)
                except Exception as exc:
                    failures += 1
                    print(f"FAIL {label}: could not run — {exc}")
                    continue
                if done.returncode != 0:
                    failures += 1
                    print(f"FAIL {label}: exit {done.returncode} — "
                          f"{(done.stdout + done.stderr).strip()[-200:]}")
                else:
                    print(f"PASS {label} — {(done.stdout.strip().splitlines() or [''])[-1][:120]}")
    if failures:
        print(f"FAIL — {failures} capability manifest problem(s)")
        return 1
    print(f"PASS — every reachable capability resolves to a schema id and a route "
          f"({ctx['manifest'].name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
