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

A surface whose capability is `not-yet` gets no receipt. The router can draw the
page and the design system documents it, so the projection lists it under
`pending` with its route, module, gates and the card that will build it — a page
that exists and cannot answer is named, never filed as shipped.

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
from urllib.parse import parse_qs, urlencode, urlsplit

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
    pending = {}
    for cells in capability_rows:
        if len(cells) != len(CAPABILITIES_HEADER):
            raise ReceiptError(
                f"{capabilities_source}: {len(cells)} cell(s) in capability row "
                f"{cells[:1]}; expected {len(CAPABILITIES_HEADER)}")
        capability, _module, entry, schema, route, status = cells
        schema = _plain(schema)
        route = _plain(route)
        if status.strip() != "shipped" or schema == NO_ROUTE or route == NO_ROUTE:
            # A `not-yet` row may still name the page it will draw: the surface
            # exists in the design and the router can draw it, but the
            # capability does not answer, so it gets a pending entry (which
            # names the card) instead of a receipt claiming a shipped page.
            if status.strip().startswith("not-yet") and schema not in (NO_ROUTE, ""):
                card = re.search(r"t_[0-9a-z]+", status.strip())
                pending[schema] = {
                    "schema": schema,
                    "capabilities": [_plain(capability)],
                    "routes": [] if route == NO_ROUTE else [route],
                    "state": "not-yet",
                    "card": card.group(0) if card else "",
                    "module": "",
                    "gates": [],
                }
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
            waiting = pending.get(schema)
            if waiting is None:
                # A surface neither shipped nor parked under a card is a table
                # that has drifted; naming it here is better than a receipt
                # with no script.
                raise ReceiptError(
                    f"{design_source}: surface {schema!r} has no shipped row and "
                    f"no not-yet row in {capabilities_source}")
            waiting["module"] = module
            waiting["gates"] = list(module_gates.get(module) or [])
            if not waiting["gates"]:
                raise ReceiptError(
                    f"{design_source}: module {module!r} names no gate script")
            continue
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
        "pending": {schema: pending[schema] for schema in sorted(pending)},
    }


# Trust describes the chain, not field ownership. The field-specific ordering
# remains docs/data-precedence.md's ladder. These are source-family declarations,
# not evidence that a particular id was found (that is the later claim ledger).
TRUST_SOURCES = {
    "client": "Client data is first-party evidence because the pinned game files "
              "come from Blizzard; it answers only fields the client carries.",
    "read-model": "The read model is first-party-derived evidence where it "
                  "projects client or server records; its community-only fields "
                  "remain community evidence, not first-party facts.",
    "kb": "The knowledge base is community evidence where its chain has no "
          "client or server record; its leaf label alone cannot establish trust.",
    "server": "The world dump is first-party-derived evidence because the "
              "server records reach us through a community TDB, not a direct "
              "first-party export.",
    "auction": "The auction cache is first-party-derived evidence because it "
               "is a saved projection of the first-party auction API, not a live book.",
    "character": "Character state is first-party evidence for what the player "
                 "captured; an addon or import transports it without observing "
                 "anything the capture did not contain.",
    "route": "The route model and quest pack are community evidence because "
             "their routes and joins are community-authored, not client records.",
    "written": "The repository documents are first-party evidence for how this "
               "site is built, not authority for facts about the game.",
}
SOURCE_FAMILIES = {
    "item-page": ("client", "read-model", "kb", "server"),
    "item-tooltip": ("client", "read-model", "kb"),
    "quest-page": ("client", "read-model", "kb"),
    "npc-page": ("read-model", "kb", "server"),
    "npc-map-page": ("client", "server", "read-model"),
    "spell-page": ("client", "read-model", "kb"),
    "set-page": ("read-model", "kb"),
    "search-results": ("read-model", "kb"),
    "stats-dashboard/1": ("read-model", "kb"),
    "character-page": ("character",),
    "dump-plan": ("character",),
    "leveling-plan": ("route", "character"),
    "quest-endpoints": ("route",),
    "drafted-guide": ("route", "character"),
    "timeline-page": ("client", "server"),
    "talents-page": ("client",),
}


def prove_url(page, claim="how-made"):
    """One stable, encoded key; no referrer and no client script required."""
    return "/prove?" + urlencode({"page": page, "claim": claim})


def _route_matches(template, page):
    """Match one local route and its fixed query facets, never a prefix."""
    try:
        wanted, actual = urlsplit(template), urlsplit(page)
    except ValueError:
        return False
    if actual.scheme or actual.netloc or actual.fragment:
        return False
    # The cannot-prove index links the documented family itself; that is also
    # a valid construction key, never a claim that a concrete entity exists.
    if template == page:
        return True
    parts = re.split(r"(\{\w+\})", wanted.path)
    pattern = "".join(r"[0-9]+" if part == "{id}" else
                      r"[^/]+" if part.startswith("{") else re.escape(part)
                      for part in parts)
    if not re.fullmatch(pattern, actual.path):
        return False
    query = parse_qs(actual.query, keep_blank_values=True)
    for key, values in parse_qs(wanted.query, keep_blank_values=True).items():
        if key not in query:
            # Missing optional input still has a construction receipt (the
            # refusal page is made by the same module).
            if any("{" in value for value in values):
                continue
            return False
        if not any("{" in value for value in values) and query[key] != values:
            return False
    return True


def proof_document(page, claim="how-made", projection=None):
    """Resolve page + claim against committed receipts, not live game data."""
    projection = load() if projection is None else projection
    document = {"page": page, "claim": claim, "receipt": None,
                "index": sorted({route for entry in projection["pages"].values()
                                 for route in entry["routes"]}),
                "construction_sources": list(projection["sources"]),
                "sources": []}
    matches = [entry for entry in projection["pages"].values()
               if any(_route_matches(route, page) for route in entry["routes"])] if page else []
    # /plan?report=1 is more specific than the generic /plan construction.
    matches.sort(key=lambda entry: max(
        (sum("{" not in value for values in parse_qs(urlsplit(route).query).values()
             for value in values) for route in entry["routes"]), default=0), reverse=True)
    if not page:
        reason, detail = "page_required", "no page id was supplied; choose a page below."
    elif not matches:
        pending = [entry for entry in projection.get("pending", {}).values()
                   if any(_route_matches(route, page) for route in entry["routes"])]
        reason = "page_not_shipped" if pending else "unknown_page"
        detail = ("this page has no shipped construction receipt."
                  if pending else "this page id has no committed construction receipt.")
    elif claim != "how-made":
        reason, detail = "claim_not_supported", (
            f"claim {claim!r} has no ledger in this slice; only how-made is supported.")
    else:
        entry = matches[0]
        document["receipt"] = entry
        families = SOURCE_FAMILIES.get(entry["schema"],
                   ("auction", "client", "kb") if entry["module"] == "wow-auction"
                   else ("written",))
        document["sources"] = [TRUST_SOURCES[key] for key in families]
        return document
    document.update(reason=reason, detail=detail)
    return document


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


SELF_CAPABILITIES = """\
| capability | module | entry point | schema id | route | status |
|---|---|---|---|---|
| alpha detail | wow-site | `wow-site/search.py` | `alpha-page` | `/alpha` | shipped |
| beta detail | wow-site | `wow-site/search.py` | `beta-page` | `/beta` | not-yet t_11112222 |
"""

SELF_DESIGN = """\
| surface | route | schema id | module | golden |
|---|---|---|---|---|
| alpha detail | `/alpha` | `alpha-page` | `wow-site` | — |
| beta detail | `/beta` | `beta-page` | `wow-site` | — |

| module | surfaces it owns | data source behind each | gate that proves it |
|---|---|---|---|
| `wow-site` | `/alpha`, `/beta` | a database | `site_gates.py` |
"""


def self_test():
    """The pending rule: a parked surface is named, a drifted one still refuses."""
    failures = 0
    document = build(SELF_CAPABILITIES, SELF_DESIGN)
    waiting = document["pending"].get("beta-page")
    if "beta-page" in document["pages"]:
        print("FAIL pending-canary: a not-yet page got a shipped receipt")
        failures += 1
    elif not waiting:
        print("FAIL pending-canary: the not-yet page is in no pending entry")
        failures += 1
    elif (waiting["module"], waiting["gates"], waiting["routes"], waiting["card"]) != \
            ("wow-site", ["testing/site_gates.py"], ["/beta"], "t_11112222"):
        print(f"FAIL pending-canary: the pending entry is {waiting}")
        failures += 1
    else:
        print("PASS pending-canary: a not-yet page is pending, named by its card")
    if "alpha-page" not in document["pages"]:
        print("FAIL pending-canary: the shipped page lost its receipt")
        failures += 1

    # The drift case: the design table names a surface, and the matrix now says
    # nothing at all about it. That is not "pending", it is an unedited table.
    drifted = SELF_CAPABILITIES.replace(
        "| beta detail | wow-site | `wow-site/search.py` | `beta-page` | `/beta` | "
        "not-yet t_11112222 |\n", "")
    if drifted == SELF_CAPABILITIES:
        print("FAIL drift-canary: cannot plant, the beta row changed")
        failures += 1
    else:
        try:
            build(drifted, SELF_DESIGN)
        except ReceiptError as error:
            if "no not-yet row" in str(error) and "beta-page" in str(error):
                print("PASS drift-canary: a surface with no row still refuses")
            else:
                print(f"FAIL drift-canary: refused for the wrong reason: {error}")
                failures += 1
        else:
            print("FAIL drift-canary: a surface with no matrix row built a document")
            failures += 1

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print("PASS self-test: every planted defect turned the projection red (2)")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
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
