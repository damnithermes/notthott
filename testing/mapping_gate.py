#!/usr/bin/env python3
"""mapping_gate.py — every map covers the build, or the page says it does not.

A renderer that looks a value up in a fixed table and falls back to a neighbour
states something confident that is not a fact. Three of those were found by
hand: the legendary quality painted purple, `$Tpunk;` drawn as "punk;", and a
synthesized world-drop aggregate about to be printed as a creature's Type. This
gate makes the class of bug mechanical.

What this refuses:

  present-uncovered   a value present in the pinned build's data that the map
                      does not name, and no declared exemption covers it. The
                      finding names the map, the value, the row count and one
                      row that proves it is there.
  quality-shield      an item quality the map does not cover on a row that
                      carries a name: `QUALITY_CLASS.get(value, "common")` would
                      paint it as the neighbouring tier. An uncovered quality
                      is only honest on a row no page draws, which is a row
                      with no name.
  exemption-drift     a declared exemption's value count or row count no longer
                      matches the data it was measured on, or the recording
                      carries no measurement for it at all.
  renderer-exclusion  an exemption says "these rows are never drawn" and a
                      renderer now draws them. Proved by rendering, not by
                      grepping for the filter: the item page for a fixture item
                      that owns an exempt row must not print the exempt value,
                      and `search.npc_items(kb, 0, "drop")` must stay empty.
  token-uncovered     a client `$X` token present in the quest prose with no
                      handler in `view.CLIENT_TOKENS`.
  token-tail          a `$g male:female;` or `$Tpayload;` construct whose
                      argument survives the substitution: the page shows a
                      fragment of the client's markup as content.
  timeline-uncovered  a ledger table with no `view.TIMELINE_TABLES` entry; the
                      page would print the raw table name as the noun.
  roadmap-uncovered   a snapshot state outside `view.ROADMAP_STATES`.

Two datasets, named apart on purpose. The **pinned build** (the gitignored KB and
read model) supplies the values that are present; it is recorded once into
`testing/fixtures/map-coverage/build.json` so CI can sweep the same set without
a 49 GB client. `--verify` re-derives the recording when the build is on the
host and refuses a stale one. The **fixture** (`testing/fixtures/chat-read-model`)
supplies the rows the renderers are exercised with, the same pair every site
gate renders.

Exit codes: 0 clean, 1 findings, 2 usage or a recording gap, 3 could not run (no
build for `--record`/`--verify`). `--verify` exits 3 when the build is absent:
not a pass, not a finding.

Run: python3 testing/mapping_gate.py                  (the committed recording)
     python3 testing/mapping_gate.py --record         (re-record from the build)
     python3 testing/mapping_gate.py --verify         (does the build still match?)
     python3 testing/mapping_gate.py --self-test      (one planted defect per rule)
     python3 testing/mapping_gate.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "testing" / "fixtures" / "map-coverage" / "build.json"
DEFAULT_MODULE = ROOT / "wow-site"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"
SCHEMA = "notthott-map-inventory/1"
KB_REL = Path("wow-sync/databases/recipes/wow-forever-db/wow_forever.db")
READ_REL = Path("wow-sync/databases/recipes/wow-forever-db/wow_read.db")
LEDGER = Path("wow-timeline/data/timeline.json")
SNAPSHOT = Path("wow-site/data/roadmap.json")


# ------------------------------------------------------------------ the maps
#
# One row per fixed table a renderer looks a datum up in. `attribute` is read
# from the module named in `module`, so the gate owns no second copy of the map:
# adding a key is an edit there, and the sweep sees it.
#
# `keys` says how an attribute becomes a set of keys, because the four shapes
# are not the same. `match` says how a datum becomes a key before the lookup —
# `_npc_classification` lowercases and strips, so the gate does too.

@dataclass(frozen=True)
class Map:
    id: str
    module: str
    attribute: str
    dataset: str
    keys: str      # "dict" | "pairs" | "tuple"
    match: str     # "exact" | "lower"
    why: str
    family: str = ""

    @property
    def data(self) -> str:
        """The recording family this map sweeps (the id unless one is shared)."""
        return self.family or self.id


MAPS: tuple[Map, ...] = (
    Map("source-kind", "view", "SOURCE_SECTIONS", "item_sources.kind", "pairs",
        "exact",
        "a kind with no section is not drawn; the page names it as unlisted"),
    Map("npc-class", "view", "NPC_CLASSES", "item_sources.extra (kind='drop')",
        "pairs", "lower",
        "an unmapped class falls back to the KB's `elite` flag"),
    Map("friendly-to", "view", "FACTION_SIDES", "npcs.friendly_to", "dict",
        "exact",
        "an unmapped side is dropped from the fact row"),
    Map("objective-kind", "quest", "OBJECTIVE_LABELS",
        "r_quest_objectives.kind", "dict", "exact",
        "an unmapped kind prints the raw kind as the label"),
    Map("client-token", "view", "CLIENT_TOKENS",
        "r_quest_detail client markup", "dict", "lower",
        "an unmapped token is stripped to its tail, or drawn verbatim"),
    Map("timeline-table", "view", "TIMELINE_TABLES", "wow-timeline ledger tables",
        "dict", "exact",
        "an unmapped table prints its own name as the noun"),
    Map("roadmap-state", "view", "ROADMAP_STATES", "wow-site/data/roadmap.json",
        "tuple", "exact",
        "a state outside the five words is drawn verbatim"),
)

# The quality maps are swept by the shield, not by `present-uncovered`: the
# uncovered value is NULL, 7,500 rows carry it, and every one of them is
# nameless. That is the only honest shape for an uncovered quality, so the rule
# is "uncovered implies nameless" rather than "no uncovered value".
QUALITY_MAPS: tuple[Map, ...] = (
    Map("quality-class", "view", "QUALITY_CLASS", "items.quality", "dict",
        "exact", "an unmapped quality paints as `common`", "quality"),
    Map("quality-name", "search", "QUALITY_NAMES", "items.quality", "dict",
        "exact", "an unmapped quality has no name to print", "quality"),
)


# --------------------------------------------------------------- exemptions
#
# The only two. Each is declared with the counts it was measured at, so a data
# change that widens or narrows the exemption has to be re-measured by a human,
# and `renderer-exclusion` proves the reason still holds.

@dataclass(frozen=True)
class Exemption:
    id: str
    map: str
    values: int
    rows: int
    predicate: str
    reason: str


EXEMPTIONS: tuple[Exemption, ...] = (
    Exemption(
        "npc-class/world-drop",
        "npc-class",
        582,
        4002,
        "item_sources.kind = 'drop' AND item_sources.source_id = 0",
        "The KB synthesizes one aggregate row per item standing in for sources "
        "nobody recorded one by one ('458 creatures'). It is not a creature and "
        "has no class, so it is excluded twice: the item page skips it "
        "(view.py, `_item_blocks`) and the NPC page guards `source_id > 0` "
        "(`search.npc_items`). A drawn row would print the aggregate as a "
        "Type and, on an NPC page, let a real creature inherit it."),
    Exemption(
        "friendly-to/null",
        "friendly-to",
        1,
        4164,
        "npcs.friendly_to IS NULL",
        "The column is optional. `_npc_facts` omits a fact row whose value is "
        "empty, which is the page keeping an optional detail blank; inventing "
        "a side would be a claim about the NPC's standing."),
)


# ------------------------------------------------------------------- helpers

def keys_of(module, spec: Map) -> set:
    """The map's keys, read from the module attribute. No second copy."""
    value = getattr(module, spec.attribute)
    if spec.keys == "dict":
        keys = set(value)
    elif spec.keys == "pairs":
        keys = {row[0] for row in value}
    elif spec.keys == "tuple":
        keys = set(value)
    else:  # pragma: no cover - a bad declaration is a programming error
        raise ValueError(f"unknown key shape {spec.keys!r}")
    if spec.match == "lower":
        return {str(key).strip().lower() for key in keys}
    return keys


def match_key(spec: Map, value):
    if value is None:
        return None
    if spec.match == "lower":
        return str(value).strip().lower()
    return value


def open_ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _row(conn, sql, args=()):
    return conn.execute(sql, args).fetchone()


# --------------------------------------------------------------- recording
#
# `--record` writes what is present in the pinned build. Deterministic: the same
# build records the same bytes, rows ordered by the query's own ORDER BY, keys
# converted to JSON scalars with a stable order.

TOKEN = re.compile(r"\$([A-Za-z])")
QUEST_TEXT_COLUMNS = ("description", "objective_text", "completion_text")


def _record_quality(kb):
    rows = kb.execute(
        "SELECT quality AS key, count(*) AS rows, "
        "sum(name IS NULL OR trim(name) = '') AS nameless "
        "FROM items GROUP BY quality ORDER BY (quality IS NULL), quality"
    ).fetchall()
    return [{"key": row["key"], "rows": row["rows"], "named": row["rows"] - (row["nameless"] or 0)}
            for row in rows]


def _record_source_kind(kb, read):
    present = {}
    for conn, label in ((kb, "item_sources"), (read, "item_source_overlay")):
        for row in conn.execute(
                f"SELECT kind, count(*) AS n FROM {label} GROUP BY kind ORDER BY kind"):
            entry = present.setdefault(row["kind"], {"key": row["kind"], "rows": 0,
                                                     "datasets": []})
            entry["rows"] += row["n"]
            entry["datasets"].append(label)
    return [present[key] for key in sorted(present)]


def _record_npc_class(kb):
    rows = kb.execute(
        "SELECT extra AS key, (source_id = 0) AS world_drop, count(*) AS n "
        "FROM item_sources WHERE kind = 'drop' "
        "GROUP BY extra, world_drop ORDER BY (extra IS NULL), extra, world_drop"
    ).fetchall()
    merged = {}
    for row in rows:
        entry = merged.setdefault(row["key"], {"key": row["key"], "rows": 0,
                                               "world_drop_rows": 0,
                                               "drawn_rows": 0})
        entry["rows"] += row["n"]
        if row["world_drop"]:
            entry["world_drop_rows"] += row["n"]
        else:
            entry["drawn_rows"] += row["n"]
    return [merged[key] for key in sorted(merged, key=lambda k: (k is None, k or ""))]


def _record_friendly_to(kb):
    rows = kb.execute(
        "SELECT friendly_to AS key, count(*) AS n FROM npcs "
        "GROUP BY friendly_to ORDER BY (friendly_to IS NULL), friendly_to"
    ).fetchall()
    return [{"key": row["key"], "rows": row["n"]} for row in rows]


def _record_objective_kind(read):
    rows = read.execute(
        "SELECT kind AS key, count(*) AS n FROM r_quest_objectives "
        "GROUP BY kind ORDER BY (kind IS NULL), kind"
    ).fetchall()
    return [{"key": row["key"], "rows": row["n"]} for row in rows]


def _record_client_token(read):
    """Every `$X` in the quest prose, with one pinned instance per token.

    The corpus is the columns `_quest_text` renders — description, objective
    text and completion text. A `$s1` in a spell description is a different
    renderer and a different token language, and is not this corpus.
    """
    found = {}
    for row in read.execute(
            "SELECT quest_id, description, objective_text, completion_text "
            "FROM r_quest_detail ORDER BY quest_id"):
        for field in QUEST_TEXT_COLUMNS:
            text = row[field]
            if not isinstance(text, str):
                continue
            for match in TOKEN.finditer(text):
                key = match.group(1).lower()
                entry = found.setdefault(key, {"key": key, "rows": 0,
                                               "sample": None})
                entry["rows"] += 1
                if entry["sample"] is None:
                    entry["sample"] = {"quest_id": row["quest_id"],
                                       "field": field, "text": text}
    return [found[key] for key in sorted(found)]


def record(kb_path: Path, read_path: Path) -> dict:
    if not kb_path.is_file():
        raise SystemExit(f"record: no pinned build at {kb_path}")
    if not read_path.is_file():
        raise SystemExit(f"record: no read model at {read_path}")
    kb, read = open_ro(kb_path), open_ro(read_path)
    try:
        kb_build = (_row(kb, "SELECT value FROM meta WHERE key = 'build'") or [None])[0]
        read_build = (_row(read, "SELECT value FROM read_model_meta "
                                 "WHERE key = 'build'") or [None])[0]
        if not kb_build or kb_build != read_build:
            raise SystemExit(
                f"record: the KB says build {kb_build!r} and the read model "
                f"{read_build!r}; a mixed build cannot be swept")
        families = {
            "quality": _record_quality(kb),
            "source-kind": _record_source_kind(kb, read),
            "npc-class": _record_npc_class(kb),
            "friendly-to": _record_friendly_to(kb),
            "objective-kind": _record_objective_kind(read),
            "client-token": _record_client_token(read),
        }
        exemptions = {}
        for exemption in EXEMPTIONS:
            present = families[exemption.map]
            if exemption.map == "npc-class":
                uncovered = [entry for entry in present
                             if _is_value(entry["key"]) and
                             str(entry["key"]).strip().lower()
                             not in _npc_class_keys()]
                values = len(uncovered)
                rows = sum(entry["world_drop_rows"] for entry in uncovered)
            elif exemption.map == "friendly-to":
                uncovered = [entry for entry in present if entry["key"] is None]
                values = len(uncovered)
                rows = sum(entry["rows"] for entry in uncovered)
            else:  # pragma: no cover - only the two declared exemptions exist
                raise SystemExit(f"record: no derivation for {exemption.id!r}")
            exemptions[exemption.id] = {"values": values, "rows": rows}
    finally:
        kb.close()
        read.close()
    return {"schema": SCHEMA, "build": kb_build,
            "recorded_from": {"kb": str(KB_REL), "read": str(READ_REL)},
            "command": "python3 testing/mapping_gate.py --record",
            "families": families, "exemptions": exemptions}


def _is_value(key) -> bool:
    """A present value is a recorded string. Blank is an absence, not a tier.

    An unrecorded `extra` prints through the absence contract (`type not
    recorded`) and lifts no classification from the drop rows; the NPC's KB
    `elite` flag is a separate fact the page already states. `friendly-to` is
    the one optional column whose blank is declared and counted below.
    """
    return key is not None and str(key).strip() != ""


def _npc_class_keys() -> set:
    """NPC_CLASSES as recorded, without importing the module (record is data-only)."""
    source = (DEFAULT_MODULE / "view.py").read_text(encoding="utf-8")
    block = source.split("NPC_CLASSES = (", 1)[1].split("\n)", 1)[0]
    return {match.group(1).strip().lower()
            for match in re.finditer(r'\("([^"]+)"', block)}


def _dump(document: dict) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


# ------------------------------------------------------------------- checks
#
# Findings are `(rule, subject, detail)` — the same shape `numbers_gate.check`
# returns, so a case can fail on the first and name it.

def _ledger_tables(root: Path) -> list[str]:
    path = Path(root) / LEDGER
    if not path.is_file():
        return []
    document = json.loads(path.read_text(encoding="utf-8"))
    tables = set()
    for build in document.get("builds") or []:
        for row in build.get("tables") or []:
            if isinstance(row, dict) and row.get("table"):
                tables.add(str(row["table"]))
        for key in ("tables_present", "tables_not_compared"):
            tables.update(str(name) for name in build.get(key) or [])
    return sorted(tables)


def _snapshot_states(root: Path) -> list[str]:
    path = Path(root) / SNAPSHOT
    if not path.is_file():
        return []
    document = json.loads(path.read_text(encoding="utf-8"))
    return sorted({str(item.get("state")) for item in document.get("items") or []
                   if isinstance(item, dict) and item.get("state")})


def _present(document: dict, spec: Map):
    """Value-present rows for one map, or None when the recording lacks it."""
    return (document.get("families") or {}).get(spec.data)


def _coverage(spec: Map, present, covered: set) -> list:
    findings = []
    for entry in present:
        key = entry.get("key")
        mapped = match_key(spec, key)
        if mapped in covered:
            continue
        if spec.id != "friendly-to" and not _is_value(key):
            continue                          # an absence, named by the page
        if spec.id == "npc-class":
            if entry.get("drawn_rows", 0) == 0:
                continue                      # every row is the world-drop extra
        elif spec.id == "friendly-to":
            if key is None or str(key).strip() == "":
                continue                      # the declared NULL exemption
        detail = (f"{entry.get('rows', 0)} row(s) present, none in "
                  f"{spec.attribute}; {spec.why}")
        if spec.id == "npc-class" and entry.get("world_drop_rows"):
            detail += (f"; {entry['world_drop_rows']} are the synthesized "
                       "world-drop row and are exempt, "
                       f"{entry.get('drawn_rows', 0)} are drawn")
        rule = {"timeline-table": "timeline-uncovered",
                "roadmap-state": "roadmap-uncovered"}.get(spec.id,
                                                          "present-uncovered")
        findings.append((rule, f"{spec.id}={key!r}", detail))
    return findings


def _exemption_findings(document: dict) -> list:
    findings = []
    declared = document.get("exemptions") or {}
    for exemption in EXEMPTIONS:
        measured = declared.get(exemption.id)
        if not measured:
            findings.append(("exemption-drift", exemption.id,
                             "the recording carries no measurement for it"))
            continue
        if measured.get("values") != exemption.values:
            findings.append((
                "exemption-drift", exemption.id,
                f"declares {exemption.values} uncovered value(s); the data has "
                f"{measured.get('values')}"))
        if measured.get("rows") != exemption.rows:
            findings.append((
                "exemption-drift", exemption.id,
                f"declares {exemption.rows} exempt row(s); the data has "
                f"{measured.get('rows')}"))
    return findings


def _quality_shield(present, quality_maps) -> list:
    findings = []
    for spec, covered in quality_maps:
        for entry in present:
            if match_key(spec, entry.get("key")) in covered:
                continue
            named = entry.get("named", entry.get("rows", 0))
            if named:
                findings.append((
                    "quality-shield", f"{spec.id}={entry.get('key')!r}",
                    f"{named} named row(s) carry an uncovered quality; "
                    f"{spec.attribute}.get would render the neighbouring tier "
                    "`common`"))
    return findings


def _token_findings(present, covered: set, render) -> list:
    """Coverage per token present, then the tail each instance must not leave.

    An uncovered token is the root and its tail is the symptom, so the coverage
    findings come first: the page's job is to name the token it cannot resolve,
    not to draw half of it.
    """
    uncovered, tails = [], []
    for entry in present:
        key = str(entry.get("key") or "").strip().lower()
        if key and key not in covered:
            sample = entry.get("sample") or {}
            uncovered.append((
                "token-uncovered", f"client-token={key!r}",
                f"{entry.get('rows', 0)} instance(s); first in quest "
                f"{sample.get('quest_id')} {sample.get('field')}: "
                f"{_excerpt(sample.get('text'))!r}"))
            continue
        sample = entry.get("sample") or {}
        text = sample.get("text")
        if not isinstance(text, str):
            continue
        rendered = render(text)
        if "$" in rendered:
            tails.append((
                "token-tail", f"client-token={key!r}",
                f"quest {sample.get('quest_id')} {sample.get('field')} still "
                f"carries `$`: {_excerpt(rendered)!r}"))
        for tail in _payload_tails(text):
            if tail in rendered:
                tails.append((
                    "token-tail", f"client-token={key!r}",
                    f"quest {sample.get('quest_id')} {sample.get('field')} "
                    f"renders the client's argument {tail!r}: "
                    f"{_excerpt(rendered)!r}"))
    return uncovered + tails


PAIR_TAIL = re.compile(r"\$[gG]\s*([^:;$]{1,30}):([^:;$]{1,30});")
TAGGED_TAIL = re.compile(r"\$[tT]([^;$]{1,40});")


def _payload_tails(text: str) -> list[str]:
    """The literal arguments a substitution must consume, not leave behind."""
    tails = []
    for match in PAIR_TAIL.finditer(text):
        tails.append(f"{match.group(1).strip()}:{match.group(2).strip()};")
    for match in TAGGED_TAIL.finditer(text):
        tails.append(match.group(1).strip() + ";")
    return [tail for tail in tails if tail not in (";", ":;")]


def _excerpt(text, limit=110):
    if not isinstance(text, str):
        return text
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


# The item page's own words for a synthesized source row. The row is not drawn
# as a table (it names no creature) and the page says so; a check on that
# sentence is what makes "removing one exclusion" observable.
AGGREGATE_NOTE = "synthesized aggregate"


def _renderer_findings(ctx, document: dict) -> list:
    """Prove the exemption's reason: the rows really are not drawn."""
    findings = []
    conn = ctx.search.connect(ctx.read_db)
    try:
        native = [row["extra"] for row in conn.execute(
            "SELECT DISTINCT extra FROM item_sources "
            "WHERE kind = 'drop' AND source_id = 0 ORDER BY extra")]
        exempt_values = {str(value) for value in native if value}
        if not exempt_values:
            exempt_values = {str(entry.get("key")) for entry in
                             document.get("families", {}).get("npc-class", [])
                             if entry.get("drawn_rows", 0) == 0 and entry.get("key")}
        item_ids = [row["item_id"] for row in conn.execute(
            "SELECT DISTINCT item_id FROM item_sources "
            "WHERE kind = 'drop' AND source_id = 0 ORDER BY item_id")]
        for item_id in item_ids:
            status, _, body, _ = ctx.server.respond(
                f"/item/{item_id}", {}, ctx.read_db, ctx.read_db)
            if status != 200:
                findings.append(("renderer-exclusion", f"item {item_id}",
                                 f"the item page answered {status}, not 200"))
                continue
            text = body.decode("utf-8", "replace")
            for value in sorted(exempt_values):
                if value in text:
                    findings.append((
                        "renderer-exclusion", f"item {item_id}",
                        f"the synthesized world-drop aggregate {value!r} is "
                        "drawn as a row"))
            # Excluded is not the same as dropped: the page has to say the row
            # exists and is a summary. Removing either view filter loses that
            # statement, and a row that is neither drawn nor named is the bug
            # class this exemption is about.
            if AGGREGATE_NOTE not in text:
                findings.append((
                    "renderer-exclusion", f"item {item_id}",
                    "the synthesized world-drop row is neither drawn nor named; "
                    f"the page no longer carries {AGGREGATE_NOTE!r}"))
        try:
            inherited = ctx.search.npc_items(conn, 0, "drop")
        except Exception as error:  # noqa: BLE001 - a refusal is not a pass
            findings.append(("renderer-exclusion", "search.npc_items(0)",
                             f"refused the synthesized id: {error}"))
        else:
            if inherited:
                findings.append((
                    "renderer-exclusion", "search.npc_items(0)",
                    f"a real NPC id would inherit {len(inherited)} synthesized "
                    "world-drop row(s)"))
    finally:
        conn.close()
    return findings


def check(ctx, inventory: Path = INVENTORY, root: Path = ROOT) -> list:
    """Run every rule against a loaded site context; return findings."""
    if not Path(inventory).is_file():
        return [("inventory-missing", str(inventory),
                 "no committed recording of the pinned build; run "
                 "`python3 testing/mapping_gate.py --record`")]
    try:
        document = json.loads(Path(inventory).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return [("inventory-unreadable", str(inventory), str(error))]
    if document.get("schema") != SCHEMA:
        return [("inventory-unreadable", str(inventory),
                 f"schema {document.get('schema')!r}, expected {SCHEMA!r}")]

    modules = {"view": ctx.view, "search": ctx.search, "quest": ctx.quest}
    findings = _exemption_findings(document)
    for spec in MAPS + QUALITY_MAPS:
        covered = keys_of(modules[spec.module], spec)
        if spec.id == "timeline-table":
            present = [{"key": name} for name in _ledger_tables(root)]
        elif spec.id == "roadmap-state":
            present = [{"key": name} for name in _snapshot_states(root)]
        elif spec in QUALITY_MAPS:
            present = _present(document, spec)
        else:
            present = _present(document, spec)
            if present is None:
                findings.append((
                    "inventory-unreadable", spec.data,
                    "the recording carries no values for this map; run "
                    "`python3 testing/mapping_gate.py --record`"))
                continue
        if spec in QUALITY_MAPS:
            continue
        if spec.id == "client-token":
            # `_token_findings` owns this map: coverage and the rendered tail
            # are one question, and two rules for one token is a duplicate.
            findings += _token_findings(present, covered, ctx.view._quest_text)
            continue
        findings += _coverage(spec, present, covered)
    for spec in QUALITY_MAPS:
        present = _present(document, spec)
        if present is None:
            findings.append(("inventory-unreadable", spec.data,
                             "the recording carries no quality values; run "
                             "`python3 testing/mapping_gate.py --record`"))
            continue
        findings += _quality_shield(
            present, [(spec, keys_of(modules[spec.module], spec))])
    findings += _fixture_quality_shield(ctx)
    findings += _renderer_findings(ctx, document)
    return findings


def _fixture_quality_shield(ctx) -> list:
    """The shield over the rows the renderers are exercised with.

    The recording carries the build's counts; this carries real rows, so a
    synthesized named NULL-quality row is a row and not a JSON edit.
    """
    conn = ctx.search.connect(ctx.read_db)
    try:
        rows = conn.execute(
            "SELECT quality, count(*) AS rows, "
            "sum(name IS NULL OR trim(name) = '') AS nameless "
            "FROM items GROUP BY quality ORDER BY (quality IS NULL), quality"
        ).fetchall()
    finally:
        conn.close()
    for spec in QUALITY_MAPS:
        covered = keys_of(getattr(ctx, spec.module), spec)
        present = [{"key": row["quality"], "rows": row["rows"],
                    "named": row["rows"] - (row["nameless"] or 0)} for row in rows]
        yield from _quality_shield(present, [(spec, covered)])


# -------------------------------------------------------------- verify/build

def build_paths(home: Path | None = None) -> tuple[Path, Path]:
    root = Path(os.environ.get("NOTTHOTT_HOME", home or ROOT))
    return root / KB_REL, root / READ_REL


def verify(inventory: Path = INVENTORY, home=None) -> int:
    kb, read = build_paths(home)
    if not kb.is_file() or not read.is_file():
        print(f"verify: could not run — no pinned build at {kb} / {read}",
              file=sys.stderr)
        return 3
    recorded = record(kb, read)
    if not Path(inventory).is_file():
        print(f"verify: no recording at {inventory}", file=sys.stderr)
        return 2
    committed = Path(inventory).read_text(encoding="utf-8")
    if _dump(recorded) != committed:
        print(f"verify: the recording is stale against the build "
              f"{recorded['build']}; run `python3 testing/mapping_gate.py "
              f"--record`")
        return 1
    print(f"verify: recording matches the pinned build {recorded['build']} "
          f"({len(recorded['families'])} families)")
    return 0


# ------------------------------------------------------------------ context

class _Context:
    """The slice of site_gates.Context this gate reads."""

    def __init__(self, module_dir, fixture):
        module_dir, fixture = Path(module_dir).resolve(), Path(fixture).resolve()
        sys.path.insert(0, str(module_dir))
        try:
            import quest  # noqa: F401
            import search  # noqa: F401
            import server  # noqa: F401
            import view  # noqa: F401
        finally:
            sys.path.remove(str(module_dir))
        self.module_dir = module_dir
        self.fixture = fixture
        self.read_db = fixture / "read.db"
        self.search = search
        self.server = server
        self.view = view
        self.quest = quest


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    """Plant one defect per rule in a throwaway copy and require the finding."""
    caught = []

    def run(module, fixture, inventory, rule, label, root=None):
        caught.append(label)
        code, out = _run_gate(module, fixture, inventory, root)
        if code == 1 and f'"rule": "{rule}"' in out:
            print(f"PASS {rule}: caught — {label}")
            return 0
        print(f"FAIL {rule}: expected a {rule} finding for {label}; exit {code}")
        print(out.strip()[:900])
        return 1

    failures = 0
    with tempfile.TemporaryDirectory(prefix="map-gate-selftest-") as tmp:
        tmp = Path(tmp)
        module = tmp / "module"
        shutil.copytree(DEFAULT_MODULE, module)
        fixture = tmp / "fixture"
        shutil.copytree(DEFAULT_FIXTURE, fixture)
        inventory = tmp / "build.json"
        shutil.copyfile(INVENTORY, inventory)

        code, out = _run_gate(module, fixture, inventory)
        if code == 0:
            print("PASS clean: the committed recording is green on the fixture")
        else:
            failures += 1
            print(f"FAIL clean: the committed recording is red; exit {code}\n"
                  f"{out.strip()[:900]}")

        def planted(name) -> tuple[dict, Path]:
            document = json.loads(inventory.read_text(encoding="utf-8"))
            path = tmp / name
            return document, path

        def write(document, path) -> Path:
            path.write_text(_dump(document), encoding="utf-8")
            return path

        # 1. A named row carrying an uncovered quality: the shield must fire.
        named = tmp / "fixture-named"
        shutil.copytree(DEFAULT_FIXTURE, named)
        conn = sqlite3.connect(str(named / "read.db"))
        try:
            conn.execute("UPDATE items SET name = 'Synthesized Custodian' "
                         "WHERE quality IS NULL")
            conn.commit()
        finally:
            conn.close()
        failures += run(module, named, inventory, "quality-shield",
                        "a named NULL-quality row")

        # 2. A present value with no map key: present-uncovered, naming it.
        document, path = planted("build-uncovered.json")
        document["families"]["source-kind"].append(
            {"key": "mail", "rows": 1, "datasets": ["item_sources"]})
        failures += run(module, fixture, write(document, path),
                        "present-uncovered", "an unlisted source kind")

        # 3. An exempt value on a row that is drawn: the exemption no longer
        #    covers it, so it is uncovered and named.
        document, path = planted("build-drawn.json")
        for entry in document["families"]["npc-class"]:
            if entry["drawn_rows"] == 0 and entry["world_drop_rows"]:
                entry["drawn_rows"] = 1
                break
        failures += run(module, fixture, write(document, path),
                        "present-uncovered", "an uncovered class on a drawn row")

        # 4. The exemption's row count moved: exemption-drift.
        document, path = planted("build-drift.json")
        document["exemptions"]["npc-class/world-drop"]["rows"] += 1
        failures += run(module, fixture, write(document, path),
                        "exemption-drift", "an exemption row count that moved")

        # 5. The item page draws the synthesized world-drop row (the
        #    `view.py` exclusion removed). Proved by rendering, not by grepping.
        plant = tmp / "module-draws"
        shutil.copytree(DEFAULT_MODULE, plant)
        _plant(plant, "view.py",
               'if kind in known_kinds and entry.get("source_id") == 0:',
               'if kind in known_kinds and entry.get("source_id") == -1:')
        failures += run(plant, fixture, inventory, "renderer-exclusion",
                        "the item page drawing a source_id=0 row")

        # 6. The NPC lookup loses its id guard (`search.py` exclusion removed):
        #    a real creature could inherit the world-drop row.
        plant = tmp / "module-inherits"
        shutil.copytree(DEFAULT_MODULE, plant)
        _plant(plant, "search.py",
               '"WHERE s.kind = ? AND s.source_id = ? AND s.source_id > 0 "',
               '"WHERE s.kind = ? AND s.source_id = ? "')
        failures += run(plant, fixture, inventory, "renderer-exclusion",
                        "search.npc_items inheriting source_id=0")

        # Token controls own their input: the live export can stop carrying $T.
        document = json.loads(inventory.read_text(encoding="utf-8"))
        document["families"]["client-token"].append({
            "key": "t", "rows": 1,
            "sample": {"quest_id": 999999, "field": "description", "text": "$Tcanary_payload;"}})
        token_inventory = tmp / "token-inventory.json"
        write(document, token_inventory)

        # 7. A token with no handler: token-uncovered, naming the quest.
        plant = tmp / "module-notoken"
        shutil.copytree(DEFAULT_MODULE, plant)
        _plant(plant, "view.py", '                 "g": "you", "t": ""}',
               '                 "g": "you"}')
        failures += run(plant, fixture, token_inventory, "token-uncovered",
                        "a client token with no handler")

        # 8. The token is handled but its argument survives (the old shape: the
        #    letter stripped, `punk;` left): token-tail.
        plant = tmp / "module-tail"
        shutil.copytree(DEFAULT_MODULE, plant)
        _plant(plant, "view.py",
               '_TAGGED_TOKEN = re.compile(r"\\$[tT]([^;$]{1,40});")',
               '_TAGGED_TOKEN = re.compile(r"\\$[tT]")')
        failures += run(plant, fixture, token_inventory, "token-tail",
                        "a handled token leaving its argument")

        # 9. A ledger table with no name: the page would print the raw table
        #    name as its noun.
        root = tmp / "root"
        (root / LEDGER).parent.mkdir(parents=True, exist_ok=True)
        ledger = json.loads((ROOT / LEDGER).read_text(encoding="utf-8"))
        for build in ledger.get("builds") or []:
            build.setdefault("tables_present", []).append("Nonsense")
            break
        (root / LEDGER).write_text(json.dumps(ledger), encoding="utf-8")
        (root / SNAPSHOT).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / SNAPSHOT, root / SNAPSHOT)
        failures += run(module, fixture, inventory, "timeline-uncovered",
                        "a ledger table with no TIMELINE_TABLES entry", root)

        # 10. A snapshot state outside the five words.
        snapshot = json.loads((ROOT / SNAPSHOT).read_text(encoding="utf-8"))
        if snapshot.get("items"):
            snapshot["items"][0]["state"] = "someday"
        (root / SNAPSHOT).write_text(json.dumps(snapshot), encoding="utf-8")
        ledger = json.loads((ROOT / LEDGER).read_text(encoding="utf-8"))
        (root / LEDGER).write_text(json.dumps(ledger), encoding="utf-8")
        failures += run(module, fixture, inventory, "roadmap-uncovered",
                        "a roadmap state outside the five words", root)

    if failures:
        print(f"\nFAIL self-test: {failures} of {len(caught)} planted defect(s) "
              "not caught")
        return 1
    print(f"\nPASS self-test: every planted defect failed the gate ({len(caught)})")
    return 0


def _plant(module, filename, old, new):
    path = Path(module) / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect, {filename} changed: "
                         f"{old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def _run_gate(module, fixture, inventory, root=None) -> tuple[int, str]:
    command = [sys.executable, str(Path(__file__).resolve()), "--json",
               "--module", str(module), "--fixture", str(fixture),
               "--inventory", str(inventory)]
    if root is not None:
        command += ["--root", str(root)]
    result = subprocess.run(command, capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


# ------------------------------------------------------------------------ cli

def verify_self_test():
    """Record independently, rederive clean, then change only a live DB row."""
    with tempfile.TemporaryDirectory(prefix="mapping-live-") as temporary:
        home = Path(temporary)
        kb, read = home / KB_REL, home / READ_REL
        kb.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEFAULT_FIXTURE / "read.db", kb)
        shutil.copyfile(DEFAULT_FIXTURE / "read.db", read)
        with sqlite3.connect(kb) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT, value TEXT)")
            conn.execute("INSERT INTO meta VALUES('build','1.60.1.71139')")
        inventory = home / "record.json"
        inventory.write_text(_dump(record(kb, read)))
        previous = os.environ.pop("NOTTHOTT_HOME", None)
        try:
            if verify(inventory, home):
                return 1
            with sqlite3.connect(kb) as conn:
                conn.execute("UPDATE items SET quality=7 WHERE id=868")
            red = verify(inventory, home)
            print(f"plant live mapping changed, recording untouched: rc={red}")
            if red != 1:
                return 1
        finally:
            if previous is not None:
                os.environ["NOTTHOTT_HOME"] = previous
    print("PASS mapping verify self-test: 1 live drift plant caught")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--record", action="store_true",
                        help="re-record the pinned build's present values")
    parser.add_argument("--verify", action="store_true",
                        help="refuse a recording that no longer matches the build")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--module", type=Path, default=DEFAULT_MODULE)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--inventory", type=Path, default=INVENTORY)
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="the tree whose ledger and roadmap are read")
    args = parser.parse_args(argv)

    if args.record:
        kb, read = build_paths()
        document = record(kb, read)
        Path(args.inventory).parent.mkdir(parents=True, exist_ok=True)
        Path(args.inventory).write_text(_dump(document), encoding="utf-8",
                                        newline="")
        print(f"record: {args.inventory} — build {document['build']}, "
              f"{len(document['families'])} families")
        return 0
    if args.verify:
        return verify_self_test() if args.self_test else verify(
            args.inventory, Path(os.environ.get("NOTTHOTT_CONTRACT_HOME", ROOT)))
    if args.self_test:
        return self_test()

    ctx = _Context(args.module, args.fixture)
    findings = check(ctx, args.inventory, args.root)
    if args.json:
        print(json.dumps({"schema": SCHEMA,
                          "findings": [{"rule": rule, "subject": subject,
                                        "detail": detail}
                                       for rule, subject, detail in findings]},
                         indent=2, ensure_ascii=False))
    else:
        for rule, subject, detail in findings:
            print(f"FAIL {rule}: {subject} — {detail}")
        print(f"{len(findings)} finding(s)" if findings
              else "PASS mapping-coverage")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
