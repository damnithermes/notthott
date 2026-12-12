#!/usr/bin/env python3
"""ground_truth.py — the ledger gate: a machine says yes or no, by name.

Card t_c6e2c20b, specification = the accepted oracle brief (card t_c561c4d9,
attachment oracle-brief.md). One rule governs the whole file:

    A row without a client query that reproduces is not a fact, it is a comment.

A contribution row is judged in the brief's order, fail-closed — a step that
cannot run is its own refusal, never a skip (``provenance_gate.py``'s exit-3
precedent, narrowed here: the world prerequisites are validated once per run,
then every row walks the same ladder):

    1. intake      page is a shipped route; surface is a ``view.py`` schema id
                   and the route at ``page`` answers it; ``(surface, field)``
                   is a matrix cell; tier is ``client``; the id derives from
                   ``(page, surface, field, value)`` and is unseen; no live row
                   already carries the key; the confirmation is not stale
                   against the pinned build's export; batch caps hold.
    2. build       the pinned export answers: exactly one build directory,
                   ``meta.build`` readable and equal to ``client.build``,
                   export bytes hash-matching the cache meta. Otherwise
                   ``unknown-build``.
    3. reproduce   the census knows the table and column; the contributor's
                   query text is a single read-only SELECT naming them (stored
                   as evidence, never executed); the gate executes ITS OWN
                   derivation from ``client.table``/``client.column``/
                   ``client.key`` against the pinned ``client_items.sqlite3``.
                   Result equal to ``value``, else ``contradicts-client`` —
                   the client wins, always, and the refusal prints both.
    4. render      the page is built through the real site stack; the
                   formatter's string for ``value`` must appear inside
                   ``renders.section``, and the surface must name its tier
                   (``docs/data-precedence.md`` rule 5). Otherwise
                   ``not-rendered``.
    5. bind        ``renders.expect`` is written HERE, from the render, and
                   frozen. A contributor-supplied expect is the free-text door
                   in another coat: the parser refuses the row for it.
    6. credit      ``confirmed.attribution`` resolves to an ``ATTRIBUTION.md``
                   row a *current* ``credits.json`` projection vouches for
                   (the ``vendor_gate.py`` mechanism). Otherwise
                   ``credit-unresolved``.
    7. admit       append the row with its verification block: gate version,
                   build, query result, rendered string, page digest, stamp.

Twelve refusal codes, each with a planted case in ``--self-test`` (do not ship
a code without one): ``contradicts-client``, ``no-client-query``,
``unknown-build``, ``not-rendered``, ``wrong-surface``, ``duplicate-fact``,
``stale-confirmation``, ``superseded-by-build``, ``credit-unresolved``,
``wrong-tier``, ``no-such-page``, ``mass-write``.

Owner rulings honoured (2026-12-12):
  * A contributor identifies by WoW character: ``confirmed.by`` carries
    ``name``, ``class``, ``race``, ``ruleset`` — four fields a player can
    state about themselves, not an email or a GitHub handle. What the Armory
    importer can and cannot prove about that identity is a review question
    (a name can be borrowed; a class/race mismatch cannot be) and is stated
    in the PR body, not invented here as a gate check.
  * Server-owned and capture-time are ONE tier, ``runtime``; the vocabulary
    is ``client`` and ``runtime``. v1 admits ``client`` rows only; a
    ``runtime`` claim is refused ``wrong-tier`` naming ``runtime`` and the pin
    it would have to carry (the dump file plus its hash, or the addon dump
    plus ``capturedAt``).

Deliberate deviations, stated so no reader has to guess:
  * ``no-client-query`` condition (b) ("table not in the census / column not
    in its census columns") is extended by one named sub-case: a census-valid
    cell for which THIS gate registers no derivation against the pinned
    ``client_items.sqlite3`` projection. The cache stores projected columns
    (``items.buy_price``), not raw DB2 names, so the derivation registry is
    the gate's own; an unregistered cell has no client query the gate can
    execute, which is what the code says.
  * ``stale-confirmation``'s wall-clock clause (freshness bound of a mode
    describing a live surface, brief question 7) is NOT implemented: no owner
    ruling exists and a clock read would break ``--replay`` reproducibility.
    The build-relative clause (``confirmed.at`` precedes the pinned build's
    export timestamp in ``meta``) fires in full.
  * ``superseded-by-build`` is reported, not written: the ledger is
    append-only and the lane that would mutate superseded blocks lands with
    the owner re-sign. ``--check`` prints the transition (old value, build
    confirmed at, new value, new build) and refuses to call the row green.
  * Mass-write caps are 10 rows per submission and 10 rows per contributor
    (brief question 4's suggested ceiling, flagged provisional there); both
    are constants below, not policy invented at runtime.

Money stays money: the ``copper`` formatter is ``wow-site/view.py``'s own
``money()``, so the gate's expected string is the string the page prints —
never a re-derivation of the split (``wow-auction/AGENTS.md``: money is
``ah_money.py``; nothing here recomputes it).

Exit codes: 0 green (everything admitted, or an empty ledger judged vacuously
green); 1 refusals, transitions or malformed rows found; 2 usage; 3 the world
prerequisite is absent and NOTHING could be verified (``provenance_gate``'s
"treat 3 as green" warning applies).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOOL = "notthott-ground-truth/1"
ROOT_DEFAULT = Path(__file__).resolve().parents[1]

# --- the row, field by field (brief section 2) --------------------------------

TOP_KEYS = ("id", "page", "surface", "field", "value", "tier", "client",
            "confirmed", "renders", "supersedes")
REQUIRED_TOP = TOP_KEYS[:-1]                      # supersedes is optional
CLIENT_KEYS = ("table", "column", "key", "build", "query")
CONFIRMED_KEYS = ("by", "at", "how", "evidence", "attribution")
BY_KEYS = ("name", "class", "race", "ruleset")
RENDERS_KEYS = ("section", "formatter", "expect")  # expect: gate-written only
VERIFICATION_KEYS = ("gate", "build", "query", "rendered", "page_digest",
                     "stamp")

TIERS = ("client", "runtime")
RUNTIME_CLASS = ("runtime", "server", "capture")   # one tier, many old names
HOW_MODES = frozenset(("vendor-window", "character-sheet", "tooltip",
                       "quest-log", "npc-gossip", "screenshot"))
FORMATTERS = frozenset(("copper", "integer", "id", "map-sentence"))
CODES = ("contradicts-client", "no-client-query", "unknown-build",
         "not-rendered", "wrong-surface", "duplicate-fact",
         "stale-confirmation", "superseded-by-build", "credit-unresolved",
         "wrong-tier", "no-such-page", "mass-write")

MAX_ROWS_PER_BATCH = 10          # brief question 4's ceiling, provisional
MAX_ROWS_PER_CONTRIBUTOR = 10    # same standing; both are constants, not policy

# Census coordinate -> pinned client_items.sqlite3 projection. The cache holds
# projected columns, not raw DB2 names; this registry IS the gate's derivation
# (see the deviation note above). Verified against the live cache schema:
# items(id, name, quality, item_level, inventory_type, stackable,
#        allowable_class, sell_price, buy_price, class_id, subclass_id,
#        icon_file_data_id).
DERIVATIONS = {
    ("ItemSparse", "BuyPrice"): ("items", "buy_price"),
    ("ItemSparse", "SellPrice"): ("items", "sell_price"),
    ("ItemSparse", "OverallQualityID"): ("items", "quality"),
    ("ItemSparse", "ItemLevel"): ("items", "item_level"),
    ("ItemSparse", "Display_lang"): ("items", "name"),
    ("Item", "IconFileDataID"): ("items", "icon_file_data_id"),
    ("Item", "ClassID"): ("items", "class_id"),
    ("Item", "SubclassID"): ("items", "subclass_id"),
}

QUERY_FORBIDDEN = re.compile(
    r"\b(ATTACH|PRAGMA|INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|REPLACE|BEGIN"
    r"|COMMIT|ROLLBACK|VACUUM|SAVEPOINT|RELEASE|LOAD EXTENSION)\b", re.I)
PAGE_ROUTE = re.compile(r"^/[A-Za-z0-9_\-./{}]+$")
ISO_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
BOUNDED = re.compile(r"^[\x20-\x7e]{1,64}$")     # printable, no free prose

BUILD_DIR_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")


class Refusal(Exception):
    """One named refusal code plus the detail that proves it fired."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class Malformed(Exception):
    """The row never reached judgement: shape, vocabulary or identity."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def canon_value(value) -> str:
    """The identity recipe's rendering of one typed literal.

    An edited row is a new row: no normalisation, no trimming, no case folds.
    Strings travel exactly as typed; ints travel as ints.
    """
    if isinstance(value, bool) or value is None:
        raise Malformed(f"value {value!r} is not a typed literal")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value
    raise Malformed(f"value {value!r} ({type(value).__name__}) is not one "
                    "typed literal (int or string)")


def derive_id(page: str, surface: str, field: str, value) -> str:
    """Immutable identity: sha256 over the canonical tuple, first 16 hex."""
    payload = "\n".join((page, surface, field, canon_value(value)))
    return "gt1-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _bounded(obj: dict, keys: tuple, what: str, required: tuple) -> dict:
    got = set(obj)
    unknown = sorted(got - set(keys))
    if unknown:
        raise Malformed(f"{what}: unknown key(s) {unknown} — no free-text "
                        f"field of any kind; allowed: {list(keys)}")
    missing = [k for k in required if k not in obj]
    if missing:
        raise Malformed(f"{what}: missing field(s) {missing}")
    return obj


def parse_row(obj, origin: str, context: str = "submission") -> dict:
    """Strict shape. Returns the row untouched except that ``id`` is verified
    against the derivation recipe (identity is recomputed, never trusted).

    ``context`` separates the two places a row lives: a SUBMISSION carries no
    ``renders.expect`` (a contributor-supplied expect would be the free-text
    door in another coat — refused here); an ADMITTED ledger row must carry
    the gate-written one, frozen at admission.
    """
    if not isinstance(obj, dict):
        raise Malformed(f"{origin}: row is not a JSON object")
    _bounded(obj, TOP_KEYS, f"{origin}: row", REQUIRED_TOP)
    for key in ("page", "surface", "field", "tier"):
        if not isinstance(obj[key], str) or not obj[key]:
            raise Malformed(f"{origin}: {key} must be a non-empty string")
    if not isinstance(obj.get("supersedes", ""), str):
        raise Malformed(f"{origin}: supersedes must be a string id")
    value = obj["value"]
    rid = derive_id(obj["page"], obj["surface"], obj["field"], value)
    if obj["id"] != rid:
        raise Malformed(f"{origin}: id {obj['id']!r} does not derive from "
                        f"(page, surface, field, value); recipe says {rid!r}")
    client = obj["client"]
    if not isinstance(client, dict):
        raise Malformed(f"{origin}: client must be an object")
    _bounded(client, CLIENT_KEYS, f"{origin}: client", CLIENT_KEYS)
    for key in ("table", "column", "build", "query"):
        if not isinstance(client[key], str) or not client[key]:
            raise Malformed(f"{origin}: client.{key} must be a non-empty string")
    if not isinstance(client["key"], (int, str)) or isinstance(client["key"], bool):
        raise Malformed(f"{origin}: client.key must be an int or digit string")
    confirmed = obj["confirmed"]
    if not isinstance(confirmed, dict):
        raise Malformed(f"{origin}: confirmed must be an object")
    _bounded(confirmed, CONFIRMED_KEYS, f"{origin}: confirmed", CONFIRMED_KEYS)
    by = confirmed["by"]
    if not isinstance(by, dict):
        raise Malformed(f"{origin}: confirmed.by must be an object carrying "
                        "name, class, race, ruleset (owner ruling 2026-12-12)")
    _bounded(by, BY_KEYS, f"{origin}: confirmed.by", BY_KEYS)
    for key in BY_KEYS:
        if not isinstance(by[key], str) or not BOUNDED.match(by[key]):
            raise Malformed(f"{origin}: confirmed.by.{key} must be a bounded "
                            "printable string (a character states these four)")
    if not isinstance(confirmed["at"], str) or not ISO_AT.match(confirmed["at"]):
        raise Malformed(f"{origin}: confirmed.at must be ISO-8601 UTC "
                        "(YYYY-MM-DDTHH:MM:SSZ)")
    if confirmed["how"] not in HOW_MODES:
        raise Malformed(f"{origin}: confirmed.how {confirmed['how']!r} is not "
                        f"in the closed enum {sorted(HOW_MODES)}")
    for key in ("evidence", "attribution"):
        token = confirmed[key]
        if not isinstance(token, str) or not token.strip():
            raise Malformed(f"{origin}: confirmed.{key} must be one artefact "
                            "token (a link, a repo-relative path, or "
                            "character:<slug>@<stamp>)")
        if key == "evidence" and re.search(r"\s", token.strip()):
            raise Malformed(f"{origin}: confirmed.evidence carries whitespace "
                            "— one artefact, not a gallery")
        if len(token) > 200:
            raise Malformed(f"{origin}: confirmed.{key} exceeds 200 characters")
    renders = obj["renders"]
    if not isinstance(renders, dict):
        raise Malformed(f"{origin}: renders must be an object")
    _bounded(renders, RENDERS_KEYS, f"{origin}: renders",
             ("section", "formatter"))
    if context == "submission" and "expect" in renders:
        raise Malformed(f"{origin}: renders.expect is written by the gate at "
                        "admission, never supplied by the contributor")
    if context == "ledger":
        expect = renders.get("expect")
        if not isinstance(expect, str) or not expect:
            raise Malformed(f"{origin}: an admitted ledger row must carry the "
                            "gate-written renders.expect, frozen at admission")
    if renders["section"] != "" and not BOUNDED.match(renders["section"] or ""):
        raise Malformed(f"{origin}: renders.section must be a bounded printable "
                        "string (the heading the value appears under)")
    if renders["formatter"] not in FORMATTERS:
        raise Malformed(f"{origin}: renders.formatter {renders['formatter']!r} "
                        f"is not in the closed enum {sorted(FORMATTERS)}")
    return obj


def ledger_row(line: str, lineno: int) -> dict:
    """One admitted ledger line: {"row": ..., "verification": ...}."""
    try:
        entry = json.loads(line)
    except ValueError as error:
        raise Malformed(f"ledger line {lineno}: not JSON ({error})") from error
    if not isinstance(entry, dict) or "row" not in entry:
        raise Malformed(f"ledger line {lineno}: expected {{'row': ..., "
                        "'verification': ...}}")
    row = entry["row"]
    verification = entry.get("verification")
    if not isinstance(verification, dict):
        raise Malformed(f"ledger line {lineno}: row carries no verification "
                        "block — a fact without its proof is not admitted")
    _bounded(verification, VERIFICATION_KEYS, f"ledger line {lineno}: "
             "verification", ("gate", "build", "rendered"))
    return parse_row(row, f"ledger line {lineno}", context="ledger")


# --- the world ---------------------------------------------------------------

class World:
    """Everything the judgement reads, resolved once per run.

    ``root`` anchors the repo-side authorities (precedence matrix, surface
    labels, capability routes, view.py schema ids, attribution ledger);
    ``tables_root`` anchors the client export; ``read_db`` the render model.
    Fixture worlds lay the attribution pair out exactly as the repo does
    (ATTRIBUTION.md at the root, wow-site/data/credits.json beneath it) so one
    loader serves both.
    """

    def __init__(self, root: Path, tables_root: Path, read_db: Path,
                 ledger: Path | None, site_root: Path | None = None,
                 kb_db: Path | None = None):
        self.root = root
        self.tables_root = tables_root
        self.read_db = read_db
        # The live tree keeps two databases: the read model AND the full KB
        # (wow_forever.db), and /item/{id} reads items out of the KB. A
        # fixture world's read.db carries the items table itself, so the KB
        # defaults to the read model unless a sibling full DB is named.
        self.kb_db = kb_db or read_db
        self.ledger = ledger
        # Where the site stack, the precedence matrix, the capability manifest
        # and view.py are read from. Fixture worlds carry an attribution pair
        # of their own and borrow the real tree's code and docs; production
        # worlds leave this None and everything resolves under ``root``.
        self.site_root = site_root or root
        self.build_dir: Path | None = None
        self.meta: dict = {}
        self.census: dict = {}
        self.matrix: dict = {}
        self.surfaces: dict = {}
        self.schemas: set = set()
        self.routes: list = []
        self.export_ns: int | None = None
        self._site = None

    # -- build step: the pinned export answers, or unknown-build --------------
    def load_build(self) -> None:
        if not self.tables_root.is_dir():
            raise Refusal("unknown-build",
                          f"client tables root absent: {self.tables_root} — a "
                          "row may not pass when the client export is absent")
        builds = sorted(p.name for p in self.tables_root.iterdir()
                        if p.is_dir() and BUILD_DIR_RE.match(p.name)
                        and self._carries_item_table(p))
        if not builds:
            raise Refusal("unknown-build",
                          f"no build directory under {self.tables_root}")
        if len(builds) > 1:
            raise Refusal("unknown-build",
                          f"{self.tables_root} holds two build directories "
                          f"({', '.join(builds)}); the gate never picks one "
                          "silently")
        self.build_dir = self.tables_root / builds[0]
        db = self.build_dir / "client_items.sqlite3"
        if not db.is_file():
            raise Refusal("unknown-build",
                          f"{db} absent: the pinned build holds no readable "
                          "cache and no export beside it")
        try:
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                rows = conn.execute("select key, value from meta").fetchall()
            finally:
                conn.close()
        except sqlite3.Error as error:
            raise Refusal("unknown-build",
                          f"meta.build unreadable ({db}): {error}") from error
        if not rows:
            raise Refusal("unknown-build", f"{db}: meta table holds no rows")
        self.meta = {str(k): v for k, v in rows}
        if "build" not in self.meta:
            raise Refusal("unknown-build", f"{db}: meta carries no build key")
        if str(self.meta.get("schema", "")) != "1":
            raise Refusal("unknown-build",
                          f"{db}: cache schema {self.meta.get('schema')!r}, "
                          "expected '1'")
        # Export bytes must hash-match the cache meta when the CSVs sit beside
        # it (the edited-export attack); the digests the cache recorded at
        # build time are the authority.
        for csv_name, meta_key in (("ItemSparse.csv", "sha256"),
                                   ("Item.csv", "item_sha256")):
            path = self.build_dir / csv_name
            recorded = str(self.meta.get(meta_key, ""))
            if path.is_file() and recorded:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest != recorded:
                    raise Refusal(
                        "unknown-build",
                        f"{path.name} bytes hash {digest[:16]}… but the cache "
                        f"meta recorded {recorded[:16]}… — an edited export "
                        "is not a build")
        stamp_keys = [int(self.meta[k]) for k in
                      ("sparse_mtime_ns", "item_mtime_ns")
                      if str(self.meta.get(k, "")).isdigit()]
        self.export_ns = max(stamp_keys) if stamp_keys else None

    @staticmethod
    def _carries_item_table(path: Path) -> bool:
        return ((path / "client_items.sqlite3").is_file()
                or (path / "ItemSparse.csv").is_file())

    def require_build(self, client_build: str) -> None:
        if not self.meta:
            self.load_build()
        if client_build != str(self.meta.get("build", "")):
            raise Refusal("unknown-build",
                          f"client.build {client_build!r} ≠ meta.build "
                          f"{self.meta.get('build')!r} (directory "
                          f"{self.build_dir.name})")

    # -- census ----------------------------------------------------------------
    def load_census(self, census_path: Path | None = None) -> None:
        candidates = [p for p in (census_path,
                                  self.tables_root / "index.json",
                                  self.tables_root.parent / "index.json")
                      if p is not None]
        for index in candidates:
            if not index.is_file():
                continue
            try:
                document = json.loads(index.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            self.census = (document.get("tables", {})
                           if isinstance(document, dict) else {})
            return
        # Absent everywhere: every row's table is then "not in index.json",
        # which is condition (b) of no-client-query, named per row.
        self.census = {}

    # -- repo-side authorities ---------------------------------------------------
    def load_authorities(self) -> None:
        sys.path.insert(0, str(ROOT_DEFAULT / "testing"))
        try:
            import precedence_gate
            text = (self.site_root / "docs" / "data-precedence.md").read_text(
                encoding="utf-8")
            self.matrix, problems = precedence_gate.parse_matrix(text)
            if problems:
                raise Refusal("unknown-build",
                              f"precedence matrix unparsable: {problems[0]}")
            self.surfaces, surf_problems = precedence_gate.parse_surfaces(text)
            if surf_problems:
                raise Refusal("unknown-build",
                              f"surface table unparsable: {surf_problems[0]}")
            self.schemas = precedence_gate.schema_ids(
                precedence_gate.view_ast(self.site_root / "wow-site" / "view.py"))
        finally:
            sys.path.pop(0)
        self.routes = _capability_routes(
            self.site_root / "wow-site" / "CAPABILITIES.md")

    def site(self):
        """The real site stack, imported once (site_gates' loader pattern)."""
        return _site_stack()

    def export_datetime(self) -> datetime | None:
        if self.export_ns is None:
            return None
        return datetime.fromtimestamp(self.export_ns / 1e9, tz=timezone.utc)


# Declared varying reads and the one write set, in the addon_harness/agy_packet
# shape: --check-bindings sends a sentinel through each varying read and
# requires the verdict to move; --header republishes them.
BINDINGS = {
    "varying_reads": {
        "client tables root": "the pinned build's export answers the value",
        "census index.json": "table/column membership decides reproducibility",
        "precedence matrix": "(surface, field) cells and the client column",
        "capability manifest": "shipped routes decide no-such-page",
        "view.py SCHEMAS + money()": "surface ids and the copper string",
        "ATTRIBUTION.md + credits.json": "the credit resolves or it does not",
        "ground-truth ledger": "liveness and duplicate-fact identity",
    },
    "writes": ["docs/qa/ground-truth.jsonl (--admit appends admitted rows "
               "with their verification blocks; nothing else is written)"],
}

_SITE = None


def _site_stack():
    global _SITE
    if _SITE is None:
        sys.path.insert(0, str(ROOT_DEFAULT / "wow-site"))
        try:
            import clientdata
            import server
            import view
        finally:
            sys.path.pop(0)
        _SITE = (server, view, clientdata)
    return _SITE


def _capability_routes(path: Path) -> list:
    """Shipped ``(template_regex, schema_id)`` pairs from CAPABILITIES.md.

    A tiny pipe-table reader on purpose: the manifest is six columns and the
    gate needs route → schema only. Parsing it locally keeps this gate from
    importing the whole capability stack for two columns.
    """
    routes = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return routes
    header = None
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("|"):
            header = None
            continue
        cells = [c.strip().strip("`").strip()
                 for c in stripped.strip("|").split("|")]
        if header is None:
            if "route" in cells and "schema id" in cells:
                header = cells
            continue
        if set(stripped.replace("|", "").strip()) <= {"-", " ", ":"}:
            continue
        if len(cells) != len(header):
            continue
        record = dict(zip(header, cells))
        if record.get("status") != "shipped":
            continue
        route = record.get("route", "")
        schema = record.get("schema id", "")
        if not route.startswith("/") or not schema:
            continue
        template = re.escape(route.split("?")[0])
        template = re.sub(r"\\\{[A-Za-z_]+\\\}", r"([^/]+)", template)
        routes.append((re.compile(f"^{template}$"), schema))
    return routes


# --- intake --------------------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().casefold()


def step_intake(row: dict, world: World, live: dict, ids: set,
                batch: dict) -> None:
    """Step 1. Everything the row claims about itself, checked against the
    repo's own authorities. First refusal wins; order is the brief's."""
    page, surface, field = row["page"], row["surface"], row["field"]
    if not page.startswith("/") or not PAGE_ROUTE.match(page):
        raise Refusal("no-such-page", f"page {page!r} is not a route shape")
    matched = [schema for pattern, schema in world.routes
               if pattern.match(page.split("?")[0])]
    if not matched:
        raise Refusal("no-such-page",
                      f"page {page!r} is not a shipped CAPABILITIES.md route")
    if surface not in world.schemas:
        raise Refusal("wrong-surface",
                      f"surface {surface!r} is not a view.py SCHEMAS id")
    if surface not in matched:
        raise Refusal("wrong-surface",
                      f"the route at {page!r} answers "
                      f"{matched[0]!r}, not {surface!r}")
    cell = world.matrix.get(field)
    if cell is None:
        raise Refusal("wrong-surface",
                      f"field {field!r} has no row in the precedence matrix; "
                      "a field with no matrix row cannot be contributed")
    if surface not in cell["surfaces"]:
        raise Refusal("wrong-surface",
                      f"the matrix says {field!r} is drawn by "
                      f"{cell['surfaces']}, not {surface!r}")
    tier = row["tier"]
    if tier != "client":
        if tier == "runtime":
            raise Refusal(
                "wrong-tier",
                "tier 'runtime': v1 admits client rows only. A runtime claim "
                "must carry its pin — the dump file plus its hash, or the "
                "addon dump plus capturedAt (owner ruling 2026-12-12)")
        if tier in RUNTIME_CLASS:
            raise Refusal(
                "wrong-tier",
                f"tier {tier!r} is a former name of the runtime tier — "
                "server-owned and capture-time are one tier, runtime; v1 "
                "admits client rows only, and a runtime claim must carry its "
                "pin (the dump file plus its hash, or the addon dump plus "
                "capturedAt)")
        raise Refusal("wrong-tier",
                      f"tier {tier!r} is not in the vocabulary {list(TIERS)} "
                      "(owner ruling 2026-12-12: server-owned and capture-time "
                      "are one tier, runtime)")
    key = (page, surface, field)
    if key in live:
        existing_id, existing_line = live[key]
        if row.get("supersedes") != existing_id:
            raise Refusal("duplicate-fact",
                          f"a live row already carries ({page}, {surface}, "
                          f"{field}): {existing_id} at ledger line {existing_line}"
                          "; a correction is a NEW row naming it in "
                          "supersedes")
    if row["id"] in ids:
        raise Refusal("duplicate-fact", f"id {row['id']!r} is already live")
    # Stale-confirmation, build-relative clause (the wall-clock clause is
    # deferred pending owner ruling — see the module docstring).
    world.require_build(row["client"]["build"])
    export_at = world.export_datetime()
    if export_at is not None:
        try:
            confirmed_at = datetime.fromisoformat(
                row["confirmed"]["at"].replace("Z", "+00:00"))
        except ValueError as error:
            raise Malformed(f"confirmed.at {row['confirmed']['at']!r} does "
                            f"not parse ({error})") from error
        if confirmed_at < export_at:
            raise Refusal(
                "stale-confirmation",
                f"confirmed {row['confirmed']['at']} precedes the pinned "
                f"build's export {export_at:%Y-%m-%dT%H:%M:%SZ} — the human "
                "looked at a different client; the row is never silently "
                "refreshed to now")
    # Supersedes must name a row that exists in this judgement's universe.
    supersedes = row.get("supersedes")
    if supersedes and supersedes not in ids and supersedes not in batch.get(
            "retiring", set()):
        raise Malformed(f"supersedes {supersedes!r} names no live row in "
                        "this submission or ledger")


def check_batch_caps(rows: list, live_names: dict) -> str | None:
    """mass-write: rows per submission over the cap, or a contributor over
    the window's cap. Batch-level, checked before any row is judged; returns
    the refusal detail, or None when the batch is within both caps."""
    if len(rows) > MAX_ROWS_PER_BATCH:
        return (f"{len(rows)} rows in one submission, over the cap of "
                f"{MAX_ROWS_PER_BATCH}")
    counts: dict = dict(live_names)
    for row in rows:
        name = row["confirmed"]["by"]["name"]
        counts[name] = counts.get(name, 0) + 1
        if counts[name] > MAX_ROWS_PER_CONTRIBUTOR:
            return (f"contributor {name!r} would reach {counts[name]} rows "
                    f"in this window, over the cap of "
                    f"{MAX_ROWS_PER_CONTRIBUTOR}")
    return None


# --- reproduce ------------------------------------------------------------------

_SQL_INJECTION_GUARD = re.compile(r"[^A-Za-z0-9_.]")


def step_reproduce(row: dict, world: World,
                   build_must_match: bool = True,
                   report_mismatch: bool = False) -> object:
    """Steps 2–3. The gate's own derivation, executed read-only.

    ``build_must_match=False`` is the decay re-run (brief section 7): the row
    was confirmed at an older build, and the question is what the CURRENT
    pinned build answers, not whether the row's build claim still stands.
    ``report_mismatch=True`` returns the derived value even when it disagrees
    with the row (the decay checker compares; admission refuses).
    """
    client = row["client"]
    if build_must_match:
        world.require_build(client["build"])
    elif not world.meta:
        world.load_build()
    table, column, key = client["table"], client["column"], client["key"]
    try:
        key = int(key)
    except (TypeError, ValueError):
        raise Refusal("no-client-query",
                      f"client.key {key!r} is not an integer row key") from None
    cell = world.matrix.get(row["field"])
    if cell is not None and cell["avail"]["client"] == "no":
        raise Refusal("no-client-query",
                      f"the matrix's client column for {row['field']!r} is "
                      "'no'; no client query may own this field")
    query = client["query"].strip()
    statements = [s for s in query.split(";") if s.strip()]
    reasons = []
    forbidden = QUERY_FORBIDDEN.search(query)
    if forbidden:
        reasons.append(f"carries {forbidden.group(0)!r} — read-only means "
                       "read-only")
    if len(statements) != 1 or not statements[0].upper().lstrip().startswith(
            "SELECT"):
        reasons.append(f"is not a single read-only SELECT: {query[:80]!r}")
    if reasons:
        raise Refusal("no-client-query",
                      "client.query " + "; ".join(reasons) + " (condition d)")
    if table.lower() not in query.lower() or column.lower() not in query.lower():
        raise Refusal("no-client-query",
                      f"client.query does not name the declared table/column "
                      f"(condition d): evidence must cohere with the "
                      f"coordinates it evidences")
    if not world.census:
        raise Refusal("no-client-query",
                      "the census index.json is unreadable or absent here, so "
                      "no table can be vouched for (condition b)")
    if table not in world.census:
        raise Refusal("no-client-query",
                      f"client.table {table!r} is not in the census "
                      f"index.json (condition b)")
    columns = world.census[table].get("columns", [])
    if column not in columns:
        raise Refusal("no-client-query",
                      f"client.column {column!r} is not a census column of "
                      f"{table} (condition b)")
    target = DERIVATIONS.get((table, column))
    if target is None:
        raise Refusal("no-client-query",
                      f"no derivation is registered for {table}.{column} "
                      "against the pinned client_items.sqlite3 projection "
                      "(condition b, named sub-case)")
    cache_table, cache_column = target
    if _SQL_INJECTION_GUARD.search(cache_table) or _SQL_INJECTION_GUARD.search(
            cache_column):
        raise Refusal("unknown-build",
                      f"derivation registry carries an unsafe identifier for "
                      f"{table}.{column}")
    db = world.build_dir / "client_items.sqlite3"
    sql = (f"SELECT {cache_column} FROM {cache_table} WHERE id = ?")
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            found = conn.execute(sql, (key,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error as error:
        raise Refusal("unknown-build",
                      f"the pinned cache could not be queried ({error})") from error
    if found is None:
        raise Refusal("contradicts-client",
                      f"the client holds no row for key {key} in {table}; "
                      f"the row claims {row['value']!r} and the export has "
                      "nothing to agree with it")
    derived = found[0]
    if derived is None:
        raise Refusal("contradicts-client",
                      f"{table}.{column}[{key}] is recorded null in the "
                      f"pinned build; the row claims {row['value']!r}")
    if not _values_agree(derived, row["value"]):
        if report_mismatch:
            return derived
        raise Refusal("contradicts-client",
                      f"row says {row['value']!r}; the pinned client "
                      f"{table}.{column}[{key}] says {derived!r} — the client "
                      "wins, always")
    return derived


def _values_agree(derived, claimed) -> bool:
    if isinstance(claimed, str):
        return str(derived) == claimed
    if isinstance(claimed, int) and isinstance(derived, int):
        return derived == claimed
    if isinstance(claimed, int):
        try:
            return int(derived) == claimed
        except (TypeError, ValueError):
            return False
    return str(derived) == str(claimed)


# --- render ---------------------------------------------------------------------

SENTENCE_MAPS_PATH = (Path(__file__).resolve().parent
                      / "fixtures" / "ground-truth" / "sentence-maps.json")


def formatter_string(formatter: str, value, view_mod) -> str | None:
    """The string the page must print for ``value`` under ``formatter``.

    ``copper`` is the renderer's own ``money()`` — the gate never re-derives
    the split (wow-auction/AGENTS.md: money lives in one place). ``map-sentence``
    reads the committed map under testing/fixtures/ground-truth/; an absent or
    unmapped value yields None and the row is refused, named.
    """
    if formatter == "copper":
        return view_mod.money(int(value))
    if formatter in ("integer", "id"):
        return str(int(value))
    if formatter == "map-sentence":
        try:
            maps = json.loads(SENTENCE_MAPS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        entry = maps.get(str(value))
        return entry if isinstance(entry, str) and entry else None
    return None


def _serialize_block(block) -> str:
    parts = []

    def walk(node):
        if isinstance(node, str):
            parts.append(node)
        elif isinstance(node, dict):
            for key in ("text", "title"):
                piece = node.get(key)
                if isinstance(piece, str):
                    parts.append(piece)
            for child in node.values():
                if isinstance(child, (dict, list)):
                    walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(block)
    return "\n".join(parts)


def step_render(row: dict, world: World) -> tuple:
    """Step 4, then step 5's binding value. Returns ``(expect, body)`` —
    the frozen expectation string and the rendered page bytes for the
    verification digest."""
    server, view, clientdata = world.site()
    page = row["page"].split("?")[0]
    saved = {name: os.environ.get(name)
             for name in ("NOTTHOTT_CLIENT_TABLES", "NOTTHOTT_HOME",
                          "NOTTHOTT_CLIENT_ITEMS_NO_CACHE")}
    os.environ["NOTTHOTT_CLIENT_TABLES"] = str(world.tables_root)
    # A CSV-bearing world is read directly and deterministically; a pruned
    # world must go through the cache's own verification, so the no-cache
    # switch is set only where the export bytes are present.
    if world.build_dir is not None and (
            world.build_dir / "ItemSparse.csv").is_file():
        os.environ["NOTTHOTT_CLIENT_ITEMS_NO_CACHE"] = "1"
    clientdata.cache_clear()
    seen_schemas: list = []
    rendered: list = []
    original = view.blocks

    def recorder(schema_id, document):
        seen_schemas.append(schema_id)
        drawn = original(schema_id, document)
        rendered.append(drawn)
        return drawn

    view.blocks = recorder
    try:
        status, _headers, body, _rest = server.respond(
            page, {}, Path(world.read_db), Path(world.kb_db), None,
            auction=None)
    finally:
        view.blocks = original
        for name, previous in saved.items():
            if previous is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = previous
    if status != 200:
        raise Refusal("not-rendered",
                      f"the site answered {status} at {row['page']!r}; a page "
                      "that does not load renders nothing")
    sections = [b for b in (blk for drawn in rendered for blk in drawn)
                if isinstance(b, dict) and b.get("kind") == "section"]
    wanted = _norm(row["renders"]["section"])
    matches = [b for b in sections
               if _norm(str(b.get("title", ""))) == wanted
               or _norm(str(b.get("title", ""))).startswith(wanted + " ")]
    if not matches:
        raise Refusal("not-rendered",
                      f"no section of the rendered page matches "
                      f"{row['renders']['section']!r} (sections present: "
                      f"{[b.get('title') for b in sections][:6]})")
    if len(matches) > 1:
        raise Refusal("not-rendered",
                      f"renders.section {row['renders']['section']!r} matches "
                      f"{len(matches)} sections; containment must be provable "
                      "in one place")
    section_text = _serialize_block(matches[0])
    whole_text = "\n".join(_serialize_block(b)
                           for drawn in rendered for b in drawn)
    expect = formatter_string(row["renders"]["formatter"], row["value"], view)
    if expect is None:
        raise Refusal("not-rendered",
                      f"formatter {row['renders']['formatter']!r} produced no "
                      f"string for {row['value']!r}; the bind step cannot "
                      "freeze an expectation it cannot compute")
    if expect not in section_text:
        raise Refusal("not-rendered",
                      f"the rendered page does not print {expect!r} inside "
                      f"section {row['renders']['section']!r}")
    labels = world.surfaces.get(row["surface"], [])
    if not labels:
        raise Refusal("not-rendered",
                      f"docs/data-precedence.md names no tier label for "
                      f"{row['surface']!r}; rule 5 cannot be checked")
    if not any(_norm(label) in _norm(whole_text) for label in labels):
        raise Refusal("not-rendered",
                      f"the page prints none of {row['surface']!r}'s tier "
                      f"labels {labels} (rule 5: every answer prints which "
                      "tier answered it)")
    if row["tier"] == "client":
        client_labels = [label for label in labels if "client" in label.lower()]
        if not client_labels or not any(
                _norm(label) in _norm(whole_text) for label in client_labels):
            raise Refusal("not-rendered",
                          "a client-tier row must land on a page whose "
                          "client-tier label is present; none of "
                          f"{client_labels} appears in the render")
    return expect, body


# --- credit ----------------------------------------------------------------------

def step_credit(row: dict, world: World) -> None:
    """Step 6. The vendor_gate mechanism, applied here directly so fixture
    worlds resolve against their own attribution pair: a current projection
    or nothing attributes."""
    attribution = row["confirmed"]["attribution"]
    ledger_path = world.root / "ATTRIBUTION.md"
    credits_path = world.root / "wow-site" / "data" / "credits.json"
    try:
        current = hashlib.sha256(ledger_path.read_bytes()).hexdigest()
    except OSError:
        current = ""
    try:
        document = json.loads(credits_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        document = {}
    sections = document.get("sections")
    names = {str(r.get("name") or "")
             for rows in (sections.values() if isinstance(sections, dict) else ())
             if isinstance(rows, list)
             for r in rows if isinstance(r, dict)} - {""}
    recorded = str(document.get("source_sha256") or "")
    if not current:
        raise Refusal("credit-unresolved",
                      "ATTRIBUTION.md is unreadable here; the one ledger "
                      "cannot vouch for any row")
    if recorded != current:
        raise Refusal("credit-unresolved",
                      f"credits.json is not a current projection of "
                      f"ATTRIBUTION.md (recorded {recorded[:16]}…, ledger "
                      f"{current[:16]}…); a stale projection attributes "
                      "nothing")
    if attribution not in names:
        raise Refusal("credit-unresolved",
                      f"confirmed.attribution {attribution!r} matches no "
                      "ATTRIBUTION.md row a current credits.json projection "
                      "vouches for")


# --- judgement -------------------------------------------------------------------

def judge_row(row: dict, world: World, live: dict, ids: set,
              batch_retiring: set, stamp: str | None) -> dict:
    """The whole ladder for one row. Returns a verdict dict."""
    result = {"id": row["id"], "verdict": "refused", "code": None,
              "detail": None, "expect": None, "verification": None}
    try:
        step_intake(row, world, live, ids, {"retiring": batch_retiring})
        derived = step_reproduce(row, world)
        expect, body = step_render(row, world)
        step_credit(row, world)
    except Refusal as refusal:
        result["code"] = refusal.code
        result["detail"] = refusal.detail
        return result
    except Malformed as malformed:
        result["code"] = "malformed"
        result["detail"] = malformed.detail
        return result
    verification = {
        "gate": TOOL,
        "build": str(world.meta.get("build", "")),
        "query": {"table": row["client"]["table"],
                  "column": row["client"]["column"],
                  "key": row["client"]["key"],
                  "result": derived},
        "rendered": expect,
        "page_digest": _page_digest(world, row["page"], body=body),
        "stamp": stamp,
    }
    result.update({"verdict": "admitted", "expect": expect,
                   "verification": verification})
    return result


def _page_digest(world: World, page: str, body=None) -> str:
    """sha256 of the rendered page. ``body`` may be supplied by the caller
    that already rendered it, so a judgement never renders twice."""
    if body is None:
        server, _view, clientdata = world.site()
        saved = os.environ.get("NOTTHOTT_CLIENT_TABLES")
        os.environ["NOTTHOTT_CLIENT_TABLES"] = str(world.tables_root)
        clientdata.cache_clear()
        try:
            _status, _h, body, _r = server.respond(page.split("?")[0], {},
                                                   Path(world.read_db),
                                                   Path(world.kb_db), None,
                                                   auction=None)
        finally:
            if saved is None:
                os.environ.pop("NOTTHOTT_CLIENT_TABLES", None)
            else:
                os.environ["NOTTHOTT_CLIENT_TABLES"] = saved
            clientdata.cache_clear()
    digest = hashlib.sha256(
        body.encode("utf-8") if isinstance(body, str) else bytes(body)
    ).hexdigest()
    return digest


def judge_batch(rows: list, world: World, live: dict | None = None,
                stamp: str | None = None) -> list:
    """Judge a submission batch against the world, updating liveness as it
    goes (a correction retires the row it supersedes; the retired row is
    recorded so a later duplicate of EITHER is caught). An over-cap batch is
    refused wholesale by name before any row is judged."""
    live = dict(live or {})
    ids = {value[0] for value in live.values()}
    retiring: set = set()
    results = []
    cap_detail = check_batch_caps(rows, _ledger_names(world))
    if cap_detail is not None:
        for index, row in enumerate(rows):
            results.append({"id": row["id"], "verdict": "refused",
                            "code": "mass-write", "detail": cap_detail,
                            "expect": None, "verification": None,
                            "line": index + 1})
        return results
    for index, row in enumerate(rows):
        supersedes = row.get("supersedes")
        if supersedes:
            retiring.add(supersedes)
        verdict = judge_row(row, world, live, ids, retiring, stamp)
        verdict["line"] = index + 1
        if verdict["verdict"] == "admitted":
            key = (row["page"], row["surface"], row["field"])
            if key in live:
                retired_id, _retired_line = live[key]
                retiring.add(retired_id)
                del live[key]
            live[key] = (row["id"], f"submission row {index + 1}")
            ids.add(row["id"])
        results.append(verdict)
    return results


def _ledger_names(world: World) -> dict:
    counts: dict = {}
    if world.ledger is None or not world.ledger.is_file():
        return counts
    try:
        lines = world.ledger.read_text(encoding="utf-8").splitlines()
    except OSError:
        return counts
    for line in lines:
        if not line.strip():
            continue
        try:
            row = ledger_row(line, 0)
        except Malformed:
            continue
        name = row["confirmed"]["by"]["name"]
        counts[name] = counts.get(name, 0) + 1
    return counts


def load_live_ledger(world: World) -> tuple:
    """Live rows of the ledger: (key -> (id, line), set(ids), names).

    A row superseded by a later row is not live; deletions are not a state,
    so superseded rows stay in the file and out of the key space.
    """
    live: dict = {}
    ids: set = set()
    lines_by_id: dict = {}
    rows: list = []
    if world.ledger is None or not world.ledger.is_file():
        return live, ids, rows
    text = world.ledger.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        row = ledger_row(line, lineno)
        rows.append((lineno, row))
        ids.add(row["id"])
        lines_by_id[row["id"]] = lineno
    superseded = {row.get("supersedes") for _ln, row in rows
                  if row.get("supersedes")}
    for lineno, row in rows:
        if row["id"] in superseded:
            continue
        key = (row["page"], row["surface"], row["field"])
        live[key] = (row["id"], lineno)
    return live, ids, rows


# --- reporting ---------------------------------------------------------------------

def report(results: list, stream=sys.stdout) -> int:
    admitted = sum(1 for r in results if r["verdict"] == "admitted")
    refused = len(results) - admitted
    for result in results:
        if result["verdict"] == "admitted":
            print(f"ADMITTED {result['id']}: expect {result['expect']!r}",
                  file=stream)
        else:
            print(f"REFUSED {result['code']} {result['id']}: "
                  f"{result['detail']}", file=stream)
    print(f"ground-truth: {admitted} admitted, {refused} refused, "
          f"{len(results)} judged", file=stream)
    return 0 if refused == 0 else 1


# --- fixture worlds (self-test and replay scaffolding, nothing else) ----------------

FIXTURE_CSV_BUILDS = {
    "1.60.1.71139": ROOT_DEFAULT / "testing" / "fixtures" / "client-build"
                     / "read" / "1.60.1.71139",
    "1.60.1.71140": ROOT_DEFAULT / "testing" / "fixtures" / "client-build"
                     / "read" / "1.60.1.71140",
}
FIXTURE_EXPORT_NS = 1796083200000000000  # 2026-12-01T00:00:00Z, fixed
# The committed census, shared by every world: fixture builds are slices of
# the same pinned build, so one authority vouches for table/column names.
REAL_CENSUS = ROOT_DEFAULT / "wow-sync" / "databases" / "polestar" / "data" \
    / "sources" / "client-tables" / "index.json"


def plant_world(tmp: Path, build: str = "1.60.1.71139",
                attribution_name: str = "Test Pilot (fixture)",
                stale_projection: bool = False,
                mutate: dict | None = None) -> World:
    """Build a hermetic world: fixture CSVs -> a pinned client_items.sqlite3
    cache in the ClientCache shape, an attribution pair, and a World pointing
    at it. Mutations are applied to the cache AFTER build so plants can edit
    one value and watch the verdict move."""
    source = FIXTURE_CSV_BUILDS[build]
    tables_root = tmp / "client-tables"
    build_dir = tables_root / build
    build_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "ItemSparse.csv", build_dir / "ItemSparse.csv")
    shutil.copy2(source / "Item.csv", build_dir / "Item.csv")
    shutil.copy2(source / "source.json", build_dir / "source.json")
    sparse = (build_dir / "ItemSparse.csv").read_bytes()
    item_csv = (build_dir / "Item.csv").read_bytes()
    sparse_rows = list(csv.DictReader(
        (build_dir / "ItemSparse.csv").open(encoding="utf-8")))
    item_rows = {r["ID"]: r for r in csv.DictReader(
        (build_dir / "Item.csv").open(encoding="utf-8"))}

    def _int(token):
        try:
            return int(token)
        except (TypeError, ValueError):
            return None

    db_path = build_dir / "client_items.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, quality INTEGER,
            item_level INTEGER, inventory_type INTEGER, stackable INTEGER,
            allowable_class INTEGER, sell_price INTEGER, buy_price INTEGER,
            class_id INTEGER, subclass_id INTEGER, icon_file_data_id INTEGER);
        CREATE TABLE icon (id INTEGER PRIMARY KEY, icon_file_data_id INTEGER);
        CREATE TABLE models (item_id INTEGER PRIMARY KEY, display_id INTEGER);
    """)
    for row in sparse_rows:
        item_id = _int(row.get("ID"))
        if item_id is None:
            continue
        joined = item_rows.get(row.get("ID"), {})
        conn.execute(
            "INSERT OR REPLACE INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (item_id, " ".join((row.get("Display_lang") or "").split()),
             _int(row.get("OverallQualityID")), _int(row.get("ItemLevel")),
             _int(row.get("InventoryType")), _int(row.get("Stackable")),
             _int(row.get("AllowableClass")), _int(row.get("SellPrice")),
             _int(row.get("BuyPrice")), _int(joined.get("ClassID")),
             _int(joined.get("SubclassID")),
             _int(joined.get("IconFileDataID"))))
    meta = {
        "build": build, "schema": "1",
        "sha256": hashlib.sha256(sparse).hexdigest(),
        "item_sha256": hashlib.sha256(item_csv).hexdigest(),
        "sparse_size": str(len(sparse)), "item_size": str(len(item_csv)),
        "sparse_mtime_ns": str(FIXTURE_EXPORT_NS),
        "item_mtime_ns": str(FIXTURE_EXPORT_NS),
        "columns": json.dumps(["inventory_type", "stackable",
                               "allowable_class", "sell_price", "buy_price"]),
    }
    conn.executemany("INSERT INTO meta (key, value) VALUES (?,?)",
                     sorted(meta.items()))
    conn.commit()
    conn.close()
    if mutate:
        conn = sqlite3.connect(db_path)
        for table, column, key, value in mutate:
            conn.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?",
                         (value, key))
        conn.commit()
        conn.close()
    attribution_root = tmp / "repo"
    (attribution_root / "wow-site" / "data").mkdir(parents=True, exist_ok=True)
    ledger_md = (f"# Attribution\n\n| Thing | Link | Notes |\n|---|---|---|\n"
                 f"| {attribution_name} | https://example.invalid | fixture |\n")
    (attribution_root / "ATTRIBUTION.md").write_text(ledger_md,
                                                     encoding="utf-8")
    recorded = ("0" * 64 if stale_projection else
                hashlib.sha256(ledger_md.encode("utf-8")).hexdigest())
    (attribution_root / "wow-site" / "data" / "credits.json").write_text(
        json.dumps({"source_sha256": recorded,
                    "sections": {"tools": [{"name": attribution_name,
                                            "href": "https://example.invalid",
                                            "link_text": attribution_name,
                                            "note": "fixture", "where": "",
                                            "list": "", "section": "tools"}]}}),
        encoding="utf-8")
    read_db = ROOT_DEFAULT / "testing" / "fixtures" / "chat-read-model" / "read.db"
    world = World(attribution_root, tables_root, read_db,
                  tmp / "ground-truth.jsonl", site_root=ROOT_DEFAULT)
    world.load_census(census_path=REAL_CENSUS)
    world.load_authorities()
    return world


def plant_row(tmp: Path, **overrides) -> dict:
    """A conforming row for the fixture world: Thunderfury's vendor charge."""
    row = {
        "id": "",
        "page": "/item/19019",
        "surface": "item-page",
        "field": "item.buy_price",
        "value": 1276777,
        "tier": "client",
        "client": {"table": "ItemSparse", "column": "BuyPrice", "key": 19019,
                   "build": "1.60.1.71139",
                   "query": "SELECT BuyPrice FROM ItemSparse WHERE ID = 19019"},
        "confirmed": {
            "by": {"name": "Test Pilot", "class": "Mage", "race": "Gnome",
                   "ruleset": "Normal"},
            "at": "2026-12-02T00:00:00Z",
            "how": "vendor-window",
            "evidence": "character:test-pilot@2026-12-02T00:00:00Z",
            "attribution": "Test Pilot (fixture)",
        },
        "renders": {"section": "From the game client", "formatter": "copper"},
    }
    row["id"] = derive_id(row["page"], row["surface"], row["field"],
                          row["value"])
    for key, value in overrides.items():
        if key == "client":
            row["client"].update(value)
        elif key == "confirmed":
            row["confirmed"].update(value)
        elif key == "renders":
            row["renders"].update(value)
        elif key in ("value", "page", "surface", "field", "tier"):
            row[key] = value
            if key in ("page", "surface", "field", "value"):
                row["id"] = derive_id(row["page"], row["surface"], row["field"],
                                      row["value"])
        else:
            row[key] = value
    return row


# --- self-test: every code, planted ------------------------------------------------

class PlantLog(list):
    """The self-test's failure list that also counts the plants that
    behaved: ``append`` stays the list's (every failure site keeps working),
    and ``_expect_refusal`` bumps ``passed`` when a planted code fires on
    its own condition with its named detail."""

    def __init__(self) -> None:
        super().__init__()
        self.passed = 0


def _expect_refusal(code: str, detail_fragments: tuple, action, label: str,
                    failures: PlantLog) -> None:
    try:
        outcome = action()
    except Refusal as refusal:
        outcome = {"code": refusal.code, "detail": refusal.detail}
    except Malformed as malformed:
        outcome = {"code": "malformed", "detail": malformed.detail}
    if not isinstance(outcome, dict) or outcome.get("code") != code:
        failures.append(f"{label}: expected {code}, got "
                        f"{outcome.get('code') if isinstance(outcome, dict) else outcome!r}")
        return
    detail = outcome.get("detail", "")
    missing = [frag for frag in detail_fragments if frag not in detail]
    if missing:
        failures.append(f"{label}: {code} fired but the detail omits {missing}")
        return
    failures.passed += 1


def self_test() -> int:
    failures: PlantLog = PlantLog()
    passed = 0
    with tempfile.TemporaryDirectory(prefix="ground-truth-selftest-") as tmp_raw:
        tmp = Path(tmp_raw)

        def fresh(**kwargs) -> World:
            return plant_world(Path(tmp) / f"w{len(list(tmp.iterdir()))}",
                               **kwargs)

        # P00 green path: the whole ladder, then admission, then re-judgement.
        world = fresh()
        row = plant_row(tmp)
        verdict = judge_row(row, world, {}, set(), set(), "2026-12-12T00:00:00Z")
        if verdict["verdict"] != "admitted" or verdict["expect"] != "127g 67s 77c":
            failures.append(f"P00 green path: {verdict}")
        else:
            passed += 1
        # Admission appends; --check re-judges the appended row green.
        ledger = world.ledger
        ledger.parent.mkdir(parents=True, exist_ok=True)
        frozen = dict(row)
        frozen["renders"] = {**row["renders"], "expect": verdict["expect"]}
        ledger.write_text(json.dumps({"row": frozen,
                                     "verification": verdict["verification"]})
                          + "\n", encoding="utf-8")
        live, ids, _rows = load_live_ledger(world)
        # Re-judge excluding the row's own admission: a ledger row must not
        # be its own duplicate.
        own_key = (row["page"], row["surface"], row["field"])
        live_again = {k: v for k, v in live.items() if k != own_key}
        again = judge_row(row, world, live_again,
                          ids - {row["id"]}, set(), None)
        if again["verdict"] != "admitted":
            failures.append(f"P00b ledger re-judgement: {again}")
        else:
            passed += 1

        # P01 contradicts-client: the value is off by one copper.
        world = fresh()
        bad = plant_row(tmp, value=1276776)
        _expect_refusal("contradicts-client", ("1276776", "1276777"),
                        lambda: judge_row(bad, world, {}, set(), set(), None),
                        "P01", failures)
        # P01b no client row at all for the key: the export holds nothing to
        # agree with, and the row still cannot pass.
        world = fresh()
        ghost2 = plant_row(tmp, page="/item/999999", value=1,
                           client={"key": 999999,
                                   "query": "SELECT BuyPrice FROM ItemSparse WHERE ID = 999999"})
        _expect_refusal("contradicts-client", ("no row for key 999999",),
                        lambda: judge_row(ghost2, world, {}, set(), set(), None),
                        "P01b", failures)

        # P02 no-client-query: all four named conditions.
        world = fresh()
        dmg = plant_row(tmp, field="item.damage",
                        client={"table": "ItemDamage", "column": "Damage",
                                "key": 19019,
                                "query": "SELECT Damage FROM ItemDamage WHERE ID = 19019"})
        _expect_refusal("no-client-query", ("matrix",),
                        lambda: judge_row(dmg, world, {}, set(), set(), None),
                        "P02a matrix column is no", failures)
        ntb = plant_row(tmp, client={"table": "NoSuchTable", "column": "X",
                                     "query": "SELECT X FROM NoSuchTable WHERE ID = 19019"})
        _expect_refusal("no-client-query", ("not in the census",),
                        lambda: judge_row(ntb, world, {}, set(), set(), None),
                        "P02b table not in census", failures)
        ncol = plant_row(tmp, client={"column": "NoSuchColumn",
                                      "query": "SELECT NoSuchColumn FROM ItemSparse WHERE ID = 19019"})
        _expect_refusal("no-client-query", ("not a census column",),
                        lambda: judge_row(ncol, world, {}, set(), set(), None),
                        "P02c column not in census", failures)
        multi = plant_row(tmp, client={"query": "SELECT BuyPrice FROM ItemSparse WHERE ID = 19019; DROP TABLE items"})
        _expect_refusal("no-client-query", ("DROP",),
                        lambda: judge_row(multi, world, {}, set(), set(), None),
                        "P02d multi-statement", failures)
        attach = plant_row(tmp, client={"query": "ATTACH DATABASE 'x' AS y; SELECT 1"})
        _expect_refusal("no-client-query", ("ATTACH",),
                        lambda: judge_row(attach, world, {}, set(), set(), None),
                        "P02e ATTACH", failures)
        unreg = plant_row(tmp, field="item.required_level",
                          client={"table": "ItemSparse", "column": "RequiredLevel",
                                  "query": "SELECT RequiredLevel FROM ItemSparse WHERE ID = 19019"})
        _expect_refusal("no-client-query", ("no derivation is registered",),
                        lambda: judge_row(unreg, world, {}, set(), set(), None),
                        "P02f derivation unregistered", failures)

        # P03 unknown-build: wrong build, absent dir, two dirs, bad hash.
        world = fresh()
        wrong_build = plant_row(tmp, client={"build": "1.60.1.71140"})
        _expect_refusal("unknown-build", ("meta.build",),
                        lambda: judge_row(wrong_build, world, {}, set(), set(), None),
                        "P03a build mismatch", failures)
        empty_root = tmp / "empty-root"
        empty_root.mkdir()
        lonely = World(ROOT_DEFAULT, empty_root, world.read_db, None)
        lonely.load_authorities()
        _expect_refusal("unknown-build", ("no build directory",),
                        lambda: judge_row(plant_row(tmp), lonely, {}, set(), set(), None),
                        "P03b build dir absent", failures)
        two = tmp / "two-builds"
        shutil.copytree(world.tables_root / "1.60.1.71139",
                        two / "1.60.1.71139")
        shutil.copytree(world.tables_root / "1.60.1.71139",
                        two / "1.60.1.71140")
        twin = World(ROOT_DEFAULT, two, world.read_db, None)
        twin.load_authorities()
        _expect_refusal("unknown-build", ("two build directories",),
                        lambda: judge_row(plant_row(tmp), twin, {}, set(), set(), None),
                        "P03c two build dirs", failures)
        edited = fresh(mutate=None)
        edited_db = (edited.tables_root / "1.60.1.71139"
                     / "client_items.sqlite3")
        conn = sqlite3.connect(edited_db)
        conn.execute("UPDATE meta SET value = ? WHERE key = 'sha256'",
                     ("f" * 64,))
        conn.commit()
        conn.close()
        # A fresh world object re-validates from disk: the recorded digest no
        # longer matches the export bytes beside it.
        fresh_edit = World(ROOT_DEFAULT, edited.tables_root, edited.read_db,
                           None, site_root=ROOT_DEFAULT)
        _expect_refusal("unknown-build", ("edited export",),
                        lambda: fresh_edit.load_build(),
                        "P03d hash mismatch", failures)

        # P04 not-rendered: right number, wrong rendering. The section exists
        # and holds the fact, but the page prints copper notation, not the
        # raw integer the row claims under formatter "integer".
        world = fresh()
        misplaced = plant_row(tmp, renders={"formatter": "integer"})
        _expect_refusal("not-rendered", ("does not print",),
                        lambda: judge_row(misplaced, world, {}, set(), set(), None),
                        "P04", failures)

        # P05 wrong-surface: the matrix does not draw this pair there.
        world = fresh()
        quest_side = plant_row(tmp, surface="quest-page", page="/quest/4126")
        _expect_refusal("wrong-surface", ("matrix says",),
                        lambda: judge_row(quest_side, world, {}, set(), set(), None),
                        "P05", failures)

        # P06 duplicate-fact: same key twice in one batch.
        world = fresh()
        first = plant_row(tmp)
        second = plant_row(tmp)
        results = judge_batch([first, second], world)
        codes = [r["code"] for r in results]
        if results[0]["verdict"] == "admitted" and codes[1] == "duplicate-fact":
            passed += 1
        else:
            failures.append(f"P06: expected admit+duplicate, got {codes}")

        # P07 stale-confirmation: looked before the export existed.
        world = fresh()
        early = plant_row(tmp, confirmed={"at": "2026-11-01T00:00:00Z"})
        _expect_refusal("stale-confirmation", ("precedes",),
                        lambda: judge_row(early, world, {}, set(), set(), None),
                        "P07", failures)

        # P08 superseded-by-build: a row confirmed at 71139 (Worn Greatsword
        # sell price 20c), re-checked against a world pinned at 71140 where
        # the same column answers 21c. The decay check re-runs the QUERY
        # only (brief section 7): the transition is reported, not written.
        ledger_d = tmp / "decay" / "ground-truth.jsonl"
        ledger_d.parent.mkdir(parents=True, exist_ok=True)
        sell_row = plant_row(tmp, field="item.sell_price", value=20,
                             client={"table": "ItemSparse",
                                     "column": "SellPrice", "key": 258882,
                                     "query": "SELECT SellPrice FROM ItemSparse WHERE ID = 258882"},
                             page="/item/258882")
        # The ledger row carries the gate-written expect as admission would;
        # 258882 is absent from the fixture read model, so the entry is
        # hand-built for the decay path rather than admitted through render.
        sale_entry = {"row": {**sell_row,
                              "renders": {**sell_row["renders"],
                                         "expect": "20c"}},
                      "verification": {"gate": TOOL, "build": "1.60.1.71139",
                                       "query": {"table": "ItemSparse",
                                                 "column": "SellPrice",
                                                 "key": 258882, "result": 20},
                                       "rendered": "20c",
                                       "page_digest": "x" * 64,
                                       "stamp": None}}
        ledger_d.write_text(json.dumps(sale_entry) + "\n", encoding="utf-8")
        world_moved = plant_world(tmp / "moved-world", build="1.60.1.71140")
        world_moved.ledger = ledger_d
        live_d, ids_d, rows_d = load_live_ledger(world_moved)
        transition = _decay_check(rows_d, world_moved)
        if any(t["code"] == "superseded-by-build" and t["new"] == 21
               and t["old"] == 20 for t in transition):
            passed += 1
        else:
            failures.append(f"P08: expected superseded-by-build 20->21, got "
                            f"{transition}")

        # P09 credit-unresolved: unknown row, and a stale projection.
        world = fresh()
        ghost_credit = plant_row(tmp, confirmed={"attribution": "Nobody Here"})
        _expect_refusal("credit-unresolved", ("matches no ATTRIBUTION.md row",),
                        lambda: judge_row(ghost_credit, world, {}, set(), set(), None),
                        "P09a unknown row", failures)
        stale_world = fresh(stale_projection=True)
        _expect_refusal("credit-unresolved", ("not a current projection",),
                        lambda: judge_row(plant_row(tmp), stale_world, {}, set(), set(), None),
                        "P09b stale projection", failures)

        # P10 wrong-tier: runtime, and the old server/capture names.
        world = fresh()
        rt = plant_row(tmp, tier="runtime")
        _expect_refusal("wrong-tier", ("runtime", "capturedAt"),
                        lambda: judge_row(rt, world, {}, set(), set(), None),
                        "P10a runtime", failures)
        sv = plant_row(tmp, tier="server")
        _expect_refusal("wrong-tier", ("one tier, runtime",),
                        lambda: judge_row(sv, world, {}, set(), set(), None),
                        "P10b server", failures)

        # P11 no-such-page.
        world = fresh()
        nowhere = plant_row(tmp, page="/warp/to/nowhere")
        _expect_refusal("no-such-page", ("not a shipped CAPABILITIES.md route",),
                        lambda: judge_row(nowhere, world, {}, set(), set(), None),
                        "P11", failures)

        # P12 mass-write: eleven rows in one submission.
        world = fresh()
        crowd = [plant_row(tmp, value=1276777 + i,
                           confirmed={"attribution": "Test Pilot (fixture)"})
                 for i in range(11)]
        results = judge_batch(crowd, world)
        if all(r["code"] == "mass-write" for r in results) and len(results) == 11:
            passed += 1
        else:
            failures.append(f"P12: expected 11 mass-write refusals, got "
                            f"{[r['code'] for r in results][:3]}…")

        # P13 malformed: the free-text door, shut.
        world = fresh()
        sneaky = plant_row(tmp)
        sneaky["note"] = "the vendor was out of stock"
        try:
            parse_row(sneaky, "P13")
            failures.append("P13: free-text key accepted")
        except Malformed as malformed:
            if "note" in malformed.detail and "free-text" in malformed.detail:
                passed += 1
            else:
                failures.append(f"P13: wrong refusal {malformed.detail}")
        contributor_expect = plant_row(tmp)
        contributor_expect["renders"]["expect"] = "127g 67s 77c"
        try:
            parse_row(contributor_expect, "P13b")
            failures.append("P13b: contributor-supplied expect accepted")
        except Malformed as malformed:
            if "never supplied by the contributor" in malformed.detail:
                passed += 1
            else:
                failures.append(f"P13b: wrong refusal {malformed.detail}")

        # P14 identity: an edited row is a new row.
        edited_value = plant_row(tmp, value=1276778)
        if edited_value["id"] != row["id"]:
            passed += 1
        else:
            failures.append("P14: id did not move with the value")

    total = passed + failures.passed + len(failures)
    status = "PASS" if not failures else "FAIL"
    print(f"{status} ground-truth self-test: {passed + failures.passed}/"
          f"{total} plants behaved; {len(failures)} failure(s)")
    for failure in failures:
        print(f"  - {failure}")
    return 0 if not failures else 1


def _decay_check(rows: list, world: World) -> list:
    """--check's decay half: for each live row, re-run the query at the
    CURRENT build (the row's own build claim is not enforced here — the
    question is whether the fact still holds). A value that differs, or a
    key the current build cannot answer, is a superseded-by-build
    transition: reported with old and new, never written back."""
    transitions = []
    for lineno, row in rows:
        try:
            derived = step_reproduce(row, world, build_must_match=False,
                                     report_mismatch=True)
        except Refusal as refusal:
            # The current build cannot reproduce the row at all: it stopped
            # reproducing, which is the same state transition.
            transitions.append({"line": lineno, "id": row["id"],
                                "code": "superseded-by-build",
                                "old": row["value"],
                                "confirmed_build": row["client"]["build"],
                                "new": None,
                                "build": str(world.meta.get("build", "")),
                                "note": refusal.detail})
            continue
        if not _values_agree(derived, row["value"]):
            transitions.append({"line": lineno, "id": row["id"],
                                "code": "superseded-by-build",
                                "old": row["value"],
                                "confirmed_build": row["client"]["build"],
                                "new": derived,
                                "build": str(world.meta.get("build", ""))})
    return transitions


# --- modes -------------------------------------------------------------------------

def cmd_self_test(_args) -> int:
    return self_test()


def cmd_replay(args) -> int:
    cases_path = Path(args.cases)
    if not cases_path.is_file():
        print(f"FAIL replay: cases file absent: {cases_path}")
        return 2
    try:
        cases = json.loads(cases_path.read_text(encoding="utf-8"))
    except ValueError as error:
        print(f"FAIL replay: cases are not JSON ({error})")
        return 2
    if not isinstance(cases, list):
        print("FAIL replay: expected a list of cases")
        return 2
    mismatches = 0
    with tempfile.TemporaryDirectory(prefix="ground-truth-replay-") as tmp_raw:
        tmp = Path(tmp_raw)
        for index, case in enumerate(cases):
            name = case.get("name", f"case-{index + 1}")
            world = plant_world(tmp / f"case{index}",
                                build=case.get("build", "1.60.1.71139"))
            rows = [parse_row(row, f"{name}: row")
                    for row in case.get("rows", [case.get("row")])]
            live = {}
            for existing in case.get("ledger", []):
                row = parse_row(existing, f"{name}: ledger row")
                live[(row["page"], row["surface"], row["field"])] = (row["id"], "ledger")
            results = judge_batch(rows, world, live=live, stamp="replay")
            expected = case.get("expect", {})
            for result, want in zip(results, expected.get("rows", [])):
                if want.get("verdict") == "admitted":
                    ok = (result["verdict"] == "admitted"
                          and result["expect"] == want.get("expect"))
                else:
                    ok = (result["verdict"] == "refused"
                          and result["code"] == want.get("code")
                          and all(frag in (result["detail"] or "")
                                  for frag in want.get("detail_contains", [])))
                if not ok:
                    mismatches += 1
                    print(f"MISMATCH {name}: got {result}, want {want}")
            print(f"replayed {name}: {[r['verdict'] for r in results]}")
    if mismatches:
        print(f"FAIL replay: {mismatches} expectation(s) missed")
        return 1
    print(f"PASS replay: {len(cases)} case(s) matched their hand-authored "
          "expectations")
    return 0


def cmd_check(args) -> int:
    ledger = Path(args.ledger)
    world = _world_from_args(args)
    world.ledger = ledger
    if not ledger.is_file():
        print(f"ledger absent: {ledger}; nothing to re-judge (vacuously green "
              "— an empty channel is not a broken gate)")
        return 0
    try:
        live, ids, rows = load_live_ledger(world)
    except Malformed as malformed:
        print(f"FAIL check: {malformed.detail}")
        return 1
    if not rows:
        print("ledger holds no rows; nothing to re-judge")
        return 0
    world.load_build()
    world.load_authorities()
    transitions = _decay_check(rows, world)
    failed_ids = {t["id"] for t in transitions}
    failures = 0
    for transition in transitions:
        failures += 1
        print(f"SUPERSEDED-BY-BUILD ledger line {transition['line']} "
              f"{transition['id']}: confirmed {transition['old']!r} at "
              f"{transition['confirmed_build']}; build "
              f"{transition['build']} now answers "
              f"{transition['new']!r}. Deletion is not a state: the row stays, "
              "the credit is withheld, and a re-confirmation is a NEW row.")
    for lineno, row in rows:
        if row["id"] in failed_ids:
            continue
        # A ledger row is never its own duplicate: judge it against the rest.
        own_key = (row["page"], row["surface"], row["field"])
        live_rest = {k: v for k, v in live.items() if k != own_key}
        verdict = judge_row(row, world, live_rest, ids - {row["id"]},
                            set(), None)
        if verdict["verdict"] != "admitted":
            failures += 1
            print(f"NO LONGER GREEN ledger line {lineno} {row['id']}: "
                  f"{verdict['code']}: {verdict['detail']}")
        else:
            print(f"GREEN ledger line {lineno} {row['id']}: reproduces at "
                  f"build {world.meta.get('build')}")
    print(f"ground-truth check: {len(rows)} live row(s), {failures} finding(s)")
    return 1 if failures else 0


def cmd_judge(args) -> int:
    world = _world_from_args(args)
    if args.rows == "-":
        text = sys.stdin.read()
    else:
        text = Path(args.rows).read_text(encoding="utf-8")
    rows = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(parse_row(json.loads(line), f"row line {lineno}"))
        except (ValueError, Malformed) as error:
            detail = getattr(error, "detail", str(error))
            print(f"MALFORMED line {lineno}: {detail}")
            return 1
    live, ids, _rows = load_live_ledger(world)
    try:
        world.load_build()
    except Refusal as refusal:
        print(f"UNVERIFIED: {refusal.code}: {refusal.detail}")
        return 3
    world.load_authorities()
    results = judge_batch(rows, world, live=live, stamp=args.stamp)
    return report(results)


def cmd_admit(args) -> int:
    world = _world_from_args(args)
    ledger = Path(args.ledger)
    world.ledger = ledger
    text = Path(args.rows).read_text(encoding="utf-8") if args.rows != "-" else sys.stdin.read()
    rows = [parse_row(json.loads(line), f"row line {n}")
            for n, line in enumerate(text.splitlines(), start=1) if line.strip()]
    live, ids, _rows = load_live_ledger(world)
    try:
        world.load_build()
    except Refusal as refusal:
        print(f"UNVERIFIED: {refusal.code}: {refusal.detail}")
        return 3
    world.load_authorities()
    results = judge_batch(rows, world, live=live, stamp=args.stamp)
    admitted = [(row, result) for row, result in zip(rows, results)
                if result["verdict"] == "admitted"]
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as handle:
        for row, result in admitted:
            # The gate writes renders.expect at admission, from the render —
            # the contributor never types it (brief section 2).
            frozen = dict(row)
            frozen["renders"] = {**row["renders"], "expect": result["expect"]}
            handle.write(json.dumps({"row": frozen,
                                     "verification": result["verification"]})
                         + "\n")
    code = report(results)
    print(f"appended {len(admitted)} admitted row(s) to {ledger}")
    return code


def cmd_measure(args) -> int:
    """Per-row cost on a real (or fixture) world: the brief's named main
    implementation risk, measured rather than assumed."""
    world = _world_from_args(args)
    try:
        world.load_build()
    except Refusal as refusal:
        print(f"UNVERIFIED: {refusal.code}: {refusal.detail}")
        return 3
    world.load_authorities()
    # Measure honestly: the confirmation stamp must postdate the export the
    # world pins, or every measured row dies of stale-confirmation before the
    # steps that carry the cost ever run.
    export_at = world.export_datetime()
    stamp_day = (export_at + timedelta(days=1) if export_at else None)
    confirmed_at = (stamp_day.strftime("%Y-%m-%dT%H:%M:%SZ")
                    if stamp_day else "2099-01-01T00:00:00Z")
    rows = []
    for offset in range(args.count):
        rows.append(plant_row(ROOT_DEFAULT, value=1276777,
                              confirmed={"at": confirmed_at,
                                         "attribution": _real_attribution(world)}))
    timings = []
    admitted = 0
    codes: dict = {}
    for row in rows:
        started = time.perf_counter()
        verdict = judge_row(row, world, {}, set(), set(), None)
        timings.append((time.perf_counter() - started) * 1000.0)
        if verdict["verdict"] == "admitted":
            admitted += 1
        else:
            codes[verdict["code"]] = codes.get(verdict["code"], 0) + 1
    print(f"measure: {len(timings)} row(s) judged against "
          f"{world.tables_root / world.build_dir.name}")
    print(f"  {admitted}/{len(timings)} admitted"
          + (f"; refusals: {codes}" if codes else ""))
    print(f"  median {statistics.median(timings):.1f} ms/row · "
          f"min {min(timings):.1f} · max {max(timings):.1f} · "
          f"mean {statistics.mean(timings):.1f}")
    return 0 if admitted == len(timings) else 1


def _real_attribution(world: World) -> str:
    sys.path.insert(0, str(ROOT_DEFAULT / "testing"))
    try:
        import vendor_gate
        names, _recorded = vendor_gate._credits_rows(world.root)
    finally:
        sys.path.pop(0)
    return sorted(names)[0] if names else "Unknown"


def cmd_header(_args) -> int:
    """The determinism header: input-derived, no clock read."""
    print(json.dumps({
        "source": ["testing/ground_truth.py",
                   "docs/data-precedence.md",
                   "wow-site/CAPABILITIES.md",
                   "wow-site/view.py",
                   "ATTRIBUTION.md",
                   "wow-site/data/credits.json"],
        "build": "registry-census/1",
        "generated_at": "input-derived; no clock read",
        "content_checked_at": "2026-12-12",
        "bindings": {"varying_reads": ["tables_root", "census index.json",
                                        "read model", "ATTRIBUTION.md",
                                        "credits.json projection", "ledger"],
                     "writes": ["ground-truth ledger (admission only)"]},
    }, indent=2))
    return 0


def cmd_check_bindings(_args) -> int:
    """Send a sentinel through each varying read; the output must move."""
    problems = []
    with tempfile.TemporaryDirectory(prefix="ground-truth-bindings-") as tmp_raw:
        tmp = Path(tmp_raw)
        world = plant_world(tmp / "w")
        baseline = judge_row(plant_row(tmp), world, {}, set(), set(), None)
        if baseline["verdict"] != "admitted":
            problems.append(f"baseline did not admit: {baseline}")
        moved = fresh_mutant(tmp, world, {"items": ("buy_price", 19019, 1)})
        outcome = judge_row(plant_row(tmp), moved, {}, set(), set(), None)
        if outcome["code"] != "contradicts-client":
            problems.append(f"tables_root sentinel did not move the verdict: "
                            f"{outcome}")
        ghost_ledger = plant_row(tmp, value=555)
        live = {(ghost_ledger["page"], ghost_ledger["surface"],
                 ghost_ledger["field"]): (ghost_ledger["id"], "seed")}
        outcome = judge_row(ghost_ledger, world, live, {ghost_ledger["id"]},
                            set(), None)
        if outcome["code"] != "duplicate-fact":
            problems.append(f"ledger sentinel did not move the verdict: "
                            f"{outcome}")
        renamed = plant_world(tmp / "w2", attribution_name="Somebody Else")
        outcome = judge_row(plant_row(tmp), renamed, {}, set(), set(), None)
        if outcome["code"] != "credit-unresolved":
            problems.append(f"attribution sentinel did not move the verdict: "
                            f"{outcome}")
    if problems:
        for problem in problems:
            print(f"FAIL check-bindings: {problem}")
        return 1
    print("PASS check-bindings: every varying read moves the verdict")
    return 0


def fresh_mutant(tmp: Path, world: World, mutations: dict) -> World:
    """Copy a world and edit one cache value (sentinel plumbing)."""
    mutant = tmp / f"mutant-{len(list(tmp.iterdir()))}"
    mutant.mkdir(parents=True)
    shutil.copytree(world.tables_root, mutant / "client-tables")
    shutil.copytree(world.root, mutant / "repo")
    for table, (column, key, value) in mutations.items():
        conn = sqlite3.connect(mutant / "client-tables" / world.build_dir.name
                               / "client_items.sqlite3")
        conn.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?",
                     (value, key))
        conn.commit()
        conn.close()
    moved = World(mutant / "repo", mutant / "client-tables", world.read_db,
                  None, site_root=world.site_root)
    moved.load_census(census_path=REAL_CENSUS)
    moved.load_authorities()
    return moved


def _world_from_args(args) -> World:
    root = Path(getattr(args, "root", None) or ROOT_DEFAULT)
    tables_root = Path(getattr(args, "tables_root", None)
                       or os.environ.get("NOTTHOTT_CLIENT_TABLES")
                       or root / "wow-sync" / "databases" / "polestar" / "data"
                       / "sources" / "client-tables")
    read_db = Path(getattr(args, "read_db", None)
                   or root / "wow-sync" / "databases" / "recipes"
                   / "wow-forever-db" / "wow_read.db")
    if not read_db.is_file():
        read_db = root / "testing" / "fixtures" / "chat-read-model" / "read.db"
    # The live tree reads items out of the full KB beside the read model
    # (search.default_paths); a fixture world's read.db carries items itself.
    kb_db = read_db.with_name("wow_forever.db")
    if not kb_db.is_file():
        kb_db = read_db
    ledger = Path(getattr(args, "ledger", None)
                  or root / "docs" / "qa" / "ground-truth.jsonl")
    world = World(root, tables_root, read_db, ledger, kb_db=kb_db)
    world.load_census()
    return world


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="ground_truth.py",
        description="The ledger gate: twelve refusal codes, four ordered "
                    "steps, no free text (card t_c6e2c20b).")
    parser.add_argument("--self-test", action="store_true",
                        help="plant every refusal code; restore itself")
    parser.add_argument("--replay", nargs="?", const=str(DEFAULT_CASES),
                        metavar="CASES",
                        help="run hand-authored cases against the real ladder")
    parser.add_argument("--check", nargs="?", const=str(DEFAULT_LEDGER),
                        metavar="LEDGER",
                        help="re-judge a ledger against the current build")
    parser.add_argument("--judge", metavar="ROWS",
                        help="judge a submission batch (JSONL or '-'), write "
                             "nothing")
    parser.add_argument("--admit", metavar="ROWS",
                        help="judge a batch and append the admitted rows "
                             "with their verification blocks")
    parser.add_argument("--measure", action="store_true",
                        help="per-row cost on the pinned export")
    parser.add_argument("--count", type=int, default=12,
                        help="rows for --measure (default 12)")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header")
    parser.add_argument("--check-bindings", action="store_true",
                        help="sentinels through every varying read")
    parser.add_argument("--stamp", default=None,
                        help="injected admission stamp (never a clock read)")
    parser.add_argument("--root")
    parser.add_argument("--tables-root")
    parser.add_argument("--read-db")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    args = parser.parse_args(argv)

    try:
        if args.self_test:
            return cmd_self_test(args)
        if args.replay is not None:
            args.cases = args.replay
            return cmd_replay(args)
        if args.check is not None:
            args.ledger = args.check
            return cmd_check(args)
        if args.judge is not None:
            args.rows = args.judge
            return cmd_judge(args)
        if args.admit is not None:
            args.rows = args.admit
            return cmd_admit(args)
        if args.measure:
            return cmd_measure(args)
        if args.header:
            return cmd_header(args)
        if args.check_bindings:
            return cmd_check_bindings(args)
    except Refusal as refusal:
        # The provenance_gate precedent: a step that cannot run is its own
        # named refusal with exit 3, never a skip and never a traceback.
        print(f"UNVERIFIED: {refusal.code}: {refusal.detail}")
        return 3
    except Malformed as malformed:
        print(f"MALFORMED: {malformed.detail}")
        return 1
    parser.print_help()
    return 2


DEFAULT_CASES = ROOT_DEFAULT / "testing" / "fixtures" / "ground-truth" \
    / "cases.json"
DEFAULT_LEDGER = ROOT_DEFAULT / "docs" / "qa" / "ground-truth.jsonl"


if __name__ == "__main__":
    sys.exit(main())