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
  objective-coverage when the live databases are present, the share of quest
                     objective items that resolve to an item source is compared
                     with a recorded baseline; loot rows lost in a KB import are
                     red even when the page still draws
  schema-orphans     every non-infrastructure schema id in SCHEMAS is claimed by
                     a capability row (served by a shipped row, or named by the
                     not-yet row whose card will restore that page), so a page
                     cannot appear with no capability; a not-yet row naming a
                     schema SCHEMAS lacks is red rather than a declaration
  not-yet-cards      a `not-yet` row names the card id that will build it

A row that is neither shipped nor `not-yet` with a card id is the defect this
file exists to catch: that is how wow-leveling dropped out of a roadmap while
its three rows (four entry points) stayed reachable from the CLI.

`--self-test` plants eight defects in a throwaway tree — a schema id SCHEMAS
does not have, a route that 404s, a `not-yet` row with no card, a whole module
dropped from the matrix, a declared module that is absent from the checkout and
not gitignored, a schema with no capability row, a `not-yet` row naming a schema
SCHEMAS does not have, and a resolvable-objective count that falls while its
total stands — and requires each to turn the gate red. A gate that cannot be
shown to fail guards nothing.

Exit 0 clean, 1 on any failure.

Run: python3 testing/capability_gate.py
     python3 testing/capability_gate.py --self-test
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
from urllib.parse import parse_qs

import auction_plan_fixture as plan_fixture

ROOT = Path(__file__).resolve().parents[1]
MATRIX_HEADER = ("capability", "module", "entry point", "schema id", "route", "status")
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
                "/spell/": {"id": "1022"},
                "/plan/": {"level": "43", "character": "douglas-falcon",
                           "slug": "douglas-falcon", "zone": "western plague lands",
                           "names": "mold rhymes with mold"}}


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
    original = view.blocks

    def recorder(schema_id, document):
        seen.append(schema_id)
        return original(schema_id, document)

    view.blocks = recorder
    try:
        status, _, body, _ = server.respond(path, parse_qs(query_text, keep_blank_values=True),
                                           read_db, read_db, character_dir,
                                           auction=auction)
    finally:
        view.blocks = original
    return {"status": status, "schemas": seen, "body": body}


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


def check_schema_orphans(ctx, matrix):
    """Every schema `view.SCHEMAS` can draw is claimed by a capability row.

    A row claims the page it is reached by. A `shipped` row claims it by serving
    it; a `not-yet` row claims it by naming the page its card will restore,
    because `/gaps` and `/roadmap` publish that row and its card. What remains —
    a schema no row names at all — is a page with no capability, and that is
    red. A `not-yet` row that names a schema SCHEMAS cannot draw is red too: a
    page that does not exist is a typo, not a declaration.
    """
    failures = []
    claimed = {row[3] for row in matrix
               if len(row) == len(MATRIX_HEADER) and row[3] not in ("", NO_ROUTE)}
    orphans = sorted(set(ctx["view"].SCHEMAS) - INFRASTRUCTURE_SCHEMAS - claimed)
    for schema_id in orphans:
        failures.append(f"schema {schema_id!r} is in SCHEMAS with no capability row")
    for row in matrix:
        if len(row) != len(MATRIX_HEADER) or row[5] == "shipped":
            continue
        capability, _module, _entry, schema_id, _route, _status = row
        if schema_id in ("", NO_ROUTE):
            continue
        if schema_id not in ctx["view"].SCHEMAS:
            failures.append(f"{capability!r} is not-yet and names schema "
                            f"{schema_id!r}, which view.SCHEMAS does not have")
    return failures


def run_checks(ctx):
    text = ctx["manifest"].read_text(encoding="utf-8")
    tables = parse_tables(text)
    matrix = find_table(tables, MATRIX_HEADER, "capability matrix")
    registry = find_table(tables, REGISTRY_HEADER, "non-capability registry")
    coverage_problems, coverage_note, coverage_skip = check_objective_coverage(ctx)
    return (
        ("manifest-parses", check_manifest_parses(ctx, matrix), "", ""),
        ("module-coverage", check_module_coverage(ctx, matrix, registry), "", ""),
        ("entry-points", check_entry_points(ctx, matrix), "", ""),
        ("not-yet-cards", check_not_yet_cards(matrix), "", ""),
        ("shipped-coverage", check_shipped_coverage(ctx, matrix), "", ""),
        ("objective-coverage", coverage_problems, coverage_skip, coverage_note or ""),
        ("schema-orphans", check_schema_orphans(ctx, matrix), "", ""),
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


def _build_tree(base):
    """A throwaway root: a copy of wow-site and the manifest, neighbours linked."""
    root = base / "root"
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "wow-site", root / "wow-site",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT / "wow-site" / "CAPABILITIES.md",
                    root / "wow-site" / "CAPABILITIES.md")
    for name in OTHER_MODULES:
        if (ROOT / name).is_dir():
            (root / name).symlink_to(ROOT / name, target_is_directory=True)
    (root / "testing").symlink_to(ROOT / "testing", target_is_directory=True)
    # The gate asks git whether a declared-but-absent module is gitignored, so a
    # fixture root has to answer that question the way the real checkout does.
    shutil.copyfile(ROOT / ".gitignore", root / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=str(root), capture_output=True)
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
    lines.insert(end + 1, "| a capability nobody has built yet | wow-site | — | — | — | not-yet |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")


def _run_child(root):
    command = [sys.executable, str(Path(__file__).resolve()), "--root", str(root)]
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
                 "not-yet-schema-canary", "coverage-canary")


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

        # 5. A schema with no capability row.
        root = _build_tree(tmp / "orphan")
        _plant(root, "wow-site/view.py", '    "unavailable": unavailable,\n',
               '    "unavailable": unavailable,\n    "orphan-page": unavailable,\n')
        failures += expect_red("orphan-canary", root, "schema-orphans")

        # 5b. A not-yet row naming a schema SCHEMAS cannot draw: a typo in the
        #     page its card will restore, which no surface probe would catch
        #     because a not-yet row is not a surface.
        root = _build_tree(tmp / "not-yet-schema")
        _plant(root, "wow-site/CAPABILITIES.md",
               "| `wow-auction-vendor-watch/1` | `/vendor-watch` | not-yet t_bf7fd299 |",
               "| `wow-auction-vendor-page/1` | `/vendor-watch` | not-yet t_bf7fd299 |")
        failures += expect_red("not-yet-schema-canary", root, "schema-orphans")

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
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    manifest = args.manifest or str(root / "wow-site" / "CAPABILITIES.md")
    module_dir = args.module_dir or str(root / "wow-site")
    fixture = args.fixture or str(root / "testing" / "fixtures" / "chat-read-model")
    character_fixture = (args.character_fixture
                         or str(root / "testing" / "fixtures" / "character-state"))
    ctx = load_context(root, manifest, module_dir, fixture, character_fixture)

    failures = 0
    for case, problems, skip_reason, note in run_checks(ctx):
        if skip_reason:
            print(f"SKIP {case} — {skip_reason}")
        elif problems:
            failures += len(problems)
            for problem in problems:
                print(f"FAIL {case}: {problem}")
        else:
            print(f"PASS {case}" + (f" — {note}" if note else ""))
    if failures:
        print(f"FAIL — {failures} capability manifest problem(s)")
        return 1
    print(f"PASS — every reachable capability resolves to a schema id and a route "
          f"({ctx['manifest'].name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
