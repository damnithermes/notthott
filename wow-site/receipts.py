"""receipts.py — the page receipt, projected once from the two tables.

Every page's footer carries three facts a reader can check: the script the
capability is reached through, the gate that proves the page, and the age of the
data behind it. Two of those are already written down once, in tables that CI
already holds true:

* `wow-site/CAPABILITIES.md` — the capability matrix. Its `entry point` column
  names the scripts a capability is reached through, and its `schema id` column
  is the page. `testing/capability_gate.py` probes every shipped row.
* `docs/design-system.md` — the project map. Its module table names the gate
  that proves each module, and its surface table joins a schema id to that
  module.

This module joins the two and writes `data/receipts.json`, which is committed.
The page reads the projection and nothing else: a request never parses markdown,
and a receipt cannot be hand-written beside the tables. `--check` refuses a
projection that has drifted from either file, and `testing/site_gates.py` runs
it, so a matrix edit that forgets the rebuild is a red gate rather than a page
that quietly disagrees with the file it claims to render.

Run:

    python3 wow-site/receipts.py --check     # projection matches both tables
    python3 wow-site/receipts.py --write     # rebuild it (a deliberate table change)
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parent
ROOT = MODULE_DIR.parent
CAPABILITIES = MODULE_DIR / "CAPABILITIES.md"
DESIGN = ROOT / "docs" / "design-system.md"
PROJECTION = MODULE_DIR / "data" / "receipts.json"

SCHEMA = "notthott-receipts/1"
CAPABILITIES_HEADER = ("capability", "module", "entry point", "schema id",
                       "route", "status")
SURFACE_HEADER = ("surface", "route", "schema id", "module", "golden")
MODULE_HEADER = ("module", "surfaces it owns", "data source behind each",
                 "gate that proves it")
NO_ROUTE = "—"
INFRASTRUCTURE = ("not-found", "unavailable")

TICKS = re.compile(r"`([^`\n]+)`")
PATH_TOKEN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*\.py$")
GATE_TOKEN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*\.py$")
# The receipt names at most three entry scripts per page; a page reached through
# more than three is a manifest row that should be split, and the trailing
# count keeps the projection honest about what it dropped.
ENTRY_LIMIT = 3


class ReceiptError(ValueError):
    """A table the projection cannot be built from, named by its file."""


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _plain(cell):
    text = cell.strip()
    while len(text) > 1 and text[0] == text[-1] and text[0] in "`*_ ":
        text = text[1:-1].strip()
    return TICKS.sub(r"\1", text)


def _tables(text):
    """Every markdown table in a document, as (header, rows) cell lists."""
    tables, current = [], []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            if current:
                tables.append(current)
                current = []
            continue
        cells = _cells(stripped)
        if all(cell and set(cell) <= set("-: ") for cell in cells):
            continue
        current.append(cells)
    if current:
        tables.append(current)
    return [(table[0], table[1:]) for table in tables if table]


def _header(cells):
    return tuple(_plain(cell) for cell in cells)


def _table(text, header, source):
    for found, rows in _tables(text):
        if _header(found) == header:
            return rows
    raise ReceiptError(
        f"{source}: no table with the header {', '.join(header)}")


def _entry_points(cell):
    """The repo-relative scripts a capability's entry cell names, in order."""
    seen, entries = set(), []
    for token in TICKS.findall(cell):
        token = token.strip()
        if not PATH_TOKEN.match(token):
            continue
        # A file's own parenthetical (`--check`, a function name) is not a path,
        # and a bare module name (`search.py`) is not repo-relative.
        if "/" not in token:
            continue
        if token not in seen:
            seen.add(token)
            entries.append(token)
    return entries


def _gates(cell):
    """The gate scripts a module row names, as repo-relative paths."""
    seen, gates = set(), []
    for token in TICKS.findall(cell):
        token = token.strip()
        if not GATE_TOKEN.match(token):
            continue
        path = token if "/" in token else f"testing/{token}"
        if path not in seen:
            seen.add(path)
            gates.append(path)
    return gates


def build(capabilities_text, design_text,
          capabilities_source="wow-site/CAPABILITIES.md",
          design_source="docs/design-system.md"):
    """The projection document for two table files. Pure: same text, same bytes."""
    capability_rows = _table(capabilities_text, CAPABILITIES_HEADER,
                             capabilities_source)

    pages = {}
    for cells in capability_rows:
        if len(cells) != len(CAPABILITIES_HEADER):
            raise ReceiptError(
                f"{capabilities_source}: {len(cells)} cell(s) in capability row "
                f"{cells[:1]}; expected {len(CAPABILITIES_HEADER)}")
        capability, _module, entry, schema, route, status = cells
        schema = _plain(schema)
        route = _plain(route)
        # A `not-yet` row that names a page is still a page: it refuses by name
        # until its card lands, and `/how` and the page's own footer carry the
        # same receipt either way. A row that names no page — schema or route
        # `—` — has nothing to receipt.
        if schema == NO_ROUTE or route == NO_ROUTE:
            continue
        if schema in INFRASTRUCTURE:
            continue
        page = pages.setdefault(schema, {
            "schema": schema,
            "capabilities": [],
            "routes": [],
            "entry_points": [],
            "module": "",
            "gates": [],
        })
        if _plain(capability) not in page["capabilities"]:
            page["capabilities"].append(_plain(capability))
        if route not in page["routes"]:
            page["routes"].append(route)
        for path in _entry_points(entry):
            if path not in page["entry_points"]:
                page["entry_points"].append(path)

    surface_rows = _table(design_text, SURFACE_HEADER, design_source)
    module_rows = _table(design_text, MODULE_HEADER, design_source)

    module_gates = {}
    for cells in module_rows:
        if len(cells) != len(MODULE_HEADER):
            raise ReceiptError(
                f"{design_source}: {len(cells)} cell(s) in module row "
                f"{cells[:1]}; expected {len(MODULE_HEADER)}")
        module_gates[_plain(cells[0])] = _gates(cells[3])

    documented = set()
    for cells in surface_rows:
        if len(cells) != len(SURFACE_HEADER):
            raise ReceiptError(
                f"{design_source}: {len(cells)} cell(s) in surface row "
                f"{cells[:1]}; expected {len(SURFACE_HEADER)}")
        _surface, _route, schema, module, _golden = cells
        schema = _plain(schema)
        module = _plain(module)
        if schema in INFRASTRUCTURE:
            continue
        documented.add(schema)
        page = pages.get(schema)
        if page is None:
            # A surface the capability matrix does not ship is a table that has
            # drifted; naming it here is better than a receipt with no script.
            raise ReceiptError(
                f"{design_source}: surface {schema!r} has no shipped row in "
                f"{capabilities_source}")
        page["module"] = module
        page["gates"] = list(module_gates.get(module) or [])
        if not page["gates"]:
            raise ReceiptError(
                f"{design_source}: module {module!r} names no gate script")

    missing = sorted(set(pages) - documented)
    if missing:
        raise ReceiptError(
            f"{design_source}: shipped schema(s) {missing} have no surface row; "
            f"the receipt has no module to name a gate from")

    for page in pages.values():
        page["entry_points_truncated"] = max(0, len(page["entry_points"])
                                             - ENTRY_LIMIT)
        page["entry_points"] = page["entry_points"][:ENTRY_LIMIT]

    return {
        "schema": SCHEMA,
        "sources": {
            capabilities_source: hashlib.sha256(
                capabilities_text.encode("utf-8")).hexdigest(),
            design_source: hashlib.sha256(
                design_text.encode("utf-8")).hexdigest(),
        },
        "pages": {schema: pages[schema] for schema in sorted(pages)},
    }


def projection_text(document):
    """The committed bytes of a projection: sorted, fixed layout, UTF-8."""
    return json.dumps(document, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def load(path=None):
    """The committed projection, as the page reads it. Never the tables."""
    source = Path(path) if path is not None else PROJECTION
    document = json.loads(source.read_text(encoding="utf-8"))
    if document.get("schema") != SCHEMA:
        raise ValueError(f"{source}: not a {SCHEMA} projection")
    return document


def check(path=None, capabilities=None, design=None):
    """(ok, message): the committed projection against both tables as they are."""
    projection = Path(path) if path is not None else PROJECTION
    capabilities_path = Path(capabilities) if capabilities is not None else CAPABILITIES
    design_path = Path(design) if design is not None else DESIGN
    try:
        expected = projection_text(build(
            capabilities_path.read_text(encoding="utf-8"),
            design_path.read_text(encoding="utf-8"),
            str(capabilities_path.relative_to(ROOT)) if capabilities_path.is_relative_to(ROOT)
            else capabilities_path.name,
            str(design_path.relative_to(ROOT)) if design_path.is_relative_to(ROOT)
            else design_path.name))
    except (OSError, ReceiptError) as error:
        return False, str(error)
    if not projection.is_file():
        return False, f"no projection at {projection}; run receipts.py --write"
    committed = projection.read_text(encoding="utf-8")
    if committed == expected:
        return True, "projection matches both tables"
    document = json.loads(committed) if committed.strip() else {}
    stale = document.get("sources") != json.loads(expected)["sources"]
    return False, ("the projection is stale" if stale
                   else "the projection does not match what the tables build") + \
        "; run python3 wow-site/receipts.py --write"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--write" in argv:
        document = build(CAPABILITIES.read_text(encoding="utf-8"),
                         DESIGN.read_text(encoding="utf-8"))
        PROJECTION.parent.mkdir(parents=True, exist_ok=True)
        PROJECTION.write_text(projection_text(document), encoding="utf-8")
        print(f"wrote {PROJECTION} ({len(document['pages'])} pages)")
        return 0
    ok, message = check()
    print(("PASS - " if ok else "FAIL - ") + message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
