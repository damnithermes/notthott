#!/usr/bin/env python3
"""numbers_gate.py — every number a seeded page prints recomputes from the build.

What this refuses:

  pin        a claim is checked against a database that is not the build the
             claim pins. `read_model_meta.build` and `client_build` must both
             be `1.60.1.71139`, the client fixture must say the same, and a
             claim that names another build is a table bug. A pinned build that
             moved is a refusal, never a silent recompute under an old claim.
  claim      a page prints a number the pinned claim table recomputes to a
             different string. The table carries the exact rendered text (the
             formatting is part of the claim: `3,450`, `9.5%`, `(6)`), the SQL
             that produces each value, and the build. The page must carry the
             pinned string, and the recomputation must render the same bytes.
  sum        a page states a count and then draws the rows it counts, and the
             two disagree: a section heading `Pieces (6)` with 5 rows, or an
             item's `vendor · 3 sellers` chip with 2 `Sold by` rows. Where a
             percentage is printed beside its own numerator and denominator,
             the arithmetic must agree to the printed precision.
  coverage   a claim-like number on a seeded page (a percentage, a
             thousands-separated count, `N of M`) is neither inside a claim's
             text nor covered by an allowlist entry that states its reason. A
             new number turns this gate red until somebody says where it came
             from; the allowlist is not a place to hide a number, so every
             entry carries a reason and, where the value is data, a proof query.
             A bare integer (item level, an id, a money string) is not a claim
             pattern: it is a row's field, and the row is what the page prints.
             The three patterns above are the ones a join, a filter or a `LIMIT`
             can move without changing any row the page draws.

Inputs: the committed read-model fixture (`testing/fixtures/chat-read-model`)
and the pinned client fixture (`testing/fixtures/client-build`), the same pair
`testing/site_gates.py` renders. No browser, no network, no clock: a freshness
age belongs to the refusal/freshness gate, not here.

Run: python3 testing/numbers_gate.py              (the seeded pages)
     python3 testing/numbers_gate.py --self-test  (one planted defect per rule)
     python3 testing/numbers_gate.py --json       (the claim table and findings)
     python3 testing/numbers_gate.py --only coverage
"""

from __future__ import annotations

import argparse
import html as html_module
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODULE = ROOT / "wow-site"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"
DEFAULT_CLIENT_FIXTURE = ROOT / "testing" / "fixtures" / "client-build"

# The one build every claim in this table was checked against. A new client
# export is a new card: the read model is rebuilt, the claims are re-measured by
# a human, and this constant moves in the same change as the numbers.
PIN = "1.60.1.71139"

RULES = ("pin", "claim", "sum", "coverage")


# ---------------------------------------------------------------- the table

@dataclass(frozen=True)
class Claim:
    """One published number: the page, the pinned text, and how to recompute it.

    `text` is what a human saw on the page and froze. `template` is the same
    line with the recomputed values substituted, so a query that moved by one
    renders different bytes than the pin. `queries` maps a template field to
    its source: a SQL statement (one row, columns by name) or `const:NAME`, a
    module constant on the site (`dump.MAX_UPLOAD_BYTES`). `formats` says how
    each value becomes text, and `why` says what the number means.
    """

    id: str
    page: str
    text: str
    template: str
    queries: tuple[tuple[str, str], ...]
    formats: tuple[tuple[str, str], ...]
    build: str
    why: str


def _sql(name, statement):
    return (name, statement)


ITEM_AVAILABILITY = (
    "SELECT count(DISTINCT source_id) AS n FROM item_sources "
    "WHERE item_id = {item} AND kind = 'vendor' AND source_id <> 0",
    "SELECT count(DISTINCT source_id) AS n FROM item_sources "
    "WHERE item_id = {item} AND kind = 'drop' AND source_id <> 0",
    "SELECT max(chance) AS n FROM item_sources "
    "WHERE item_id = {item} AND kind = 'drop' AND source_id <> 0",
)

CLAIMS: tuple[Claim, ...] = (
    Claim(
        id="home/read-model",
        page="/",
        text="Read model: 15 items · 3 quests · 4 NPCs",
        template="Read model: {items} items · {quests} quests · {npcs} NPCs",
        queries=(
            _sql("items", "SELECT count(*) AS n FROM r_items"),
            _sql("quests", "SELECT count(*) AS n FROM r_quests"),
            _sql("npcs", "SELECT count(*) AS n FROM r_npcs"),
        ),
        formats=(("items", "count"), ("quests", "count"), ("npcs", "count")),
        build=PIN,
        why="the footer counts every page carries, counted from the tables the "
            "read model serves rather than read back from its own snapshot",
    ),
    Claim(
        id="set/1/pieces",
        page="/set/1",
        text="Pieces (6)",
        template="Pieces ({pieces})",
        queries=(_sql("pieces", "SELECT item_ids_json AS ids FROM db2_item_sets "
                                "WHERE set_id = '1'"),),
        formats=(("pieces", "piece_count"),),
        build=PIN,
        why="a set's piece list, de-duplicated the way the page joins it",
    ),
    Claim(
        id="set/1/unnamed-pieces",
        page="/set/1",
        text="1 of 6 pieces have no name recorded",
        template="{unnamed} of {pieces} pieces have no name recorded",
        queries=(
            _sql("pieces", "SELECT item_ids_json AS ids FROM db2_item_sets "
                           "WHERE set_id = '1'"),
            _sql("unnamed",
                 "SELECT count(*) AS n FROM ("
                 "SELECT DISTINCT CAST(j.value AS INTEGER) AS id "
                 "FROM json_each((SELECT item_ids_json FROM db2_item_sets "
                 "WHERE set_id = '1')) AS j) AS pieces "
                 "LEFT JOIN items AS i ON i.id = pieces.id "
                 "WHERE i.name IS NULL OR i.name = ''"),
        ),
        formats=(("pieces", "piece_count"), ("unnamed", "count")),
        build=PIN,
        why="t_131008be (D3): the set page counts its pieces with no recorded "
            "name and prints each as an explicit unknown; the count "
            "recomputes from the piece list joined to items, de-duplicated "
            "the way the page joins it",
    ),
    Claim(
        id="set/1/bonuses",
        page="/set/1",
        text="Set bonuses (4)",
        template="Set bonuses ({bonuses})",
        queries=(_sql("bonuses", "SELECT count(*) AS n FROM db2_item_set_spells "
                                 "WHERE set_id = '1'"),),
        formats=(("bonuses", "count"),),
        build=PIN,
        why="the threshold rows the set records, never a derived bonus",
    ),
    Claim(
        id="set/9001/pieces",
        page="/set/9001",
        text="Pieces (3)",
        template="Pieces ({pieces})",
        queries=(_sql("pieces", "SELECT item_ids_json AS ids FROM db2_item_sets "
                                "WHERE set_id = '9001'"),),
        formats=(("pieces", "piece_count"),),
        build=PIN,
        why="a set whose piece list includes an id the database cannot name",
    ),
    Claim(
        id="set/9001/unnamed-pieces",
        page="/set/9001",
        text="1 of 3 pieces have no name recorded",
        template="{unnamed} of {pieces} pieces have no name recorded",
        queries=(
            _sql("pieces", "SELECT item_ids_json AS ids FROM db2_item_sets "
                           "WHERE set_id = '9001'"),
            _sql("unnamed",
                 "SELECT count(*) AS n FROM ("
                 "SELECT DISTINCT CAST(j.value AS INTEGER) AS id "
                 "FROM json_each((SELECT item_ids_json FROM db2_item_sets "
                 "WHERE set_id = '9001')) AS j) AS pieces "
                 "LEFT JOIN items AS i ON i.id = pieces.id "
                 "WHERE i.name IS NULL OR i.name = ''"),
        ),
        formats=(("pieces", "piece_count"), ("unnamed", "count")),
        build=PIN,
        why="t_131008be (D3): a piece id the database does not hold is "
            "counted with the pieces it has no name for, and printed as an "
            "explicit unknown",
    ),
    Claim(
        id="set/9001/bonuses",
        page="/set/9001",
        text="Set bonuses (2)",
        template="Set bonuses ({bonuses})",
        queries=(_sql("bonuses", "SELECT count(*) AS n FROM db2_item_set_spells "
                                 "WHERE set_id = '9001'"),),
        formats=(("bonuses", "count"),),
        build=PIN,
        why="a threshold whose spell row is missing is still a recorded row",
    ),
    Claim(
        id="item/868/availability",
        page="/item/868",
        text="vendor · 2 sellers · drops · up to 3.5% from 2 NPCs",
        template="vendor · {vendors} sellers · drops · up to {best} from "
                 "{drops} NPCs",
        queries=(
            _sql("vendors", ITEM_AVAILABILITY[0].format(item=868)),
            _sql("drops", ITEM_AVAILABILITY[1].format(item=868)),
            _sql("best", ITEM_AVAILABILITY[2].format(item=868)),
        ),
        formats=(("vendors", "count"), ("drops", "count"), ("best", "percent")),
        build=PIN,
        why="the availability chip: distinct source ids, and the world-drop "
            "aggregate row (source_id 0) is not an NPC",
    ),
    Claim(
        id="item/4242/availability",
        page="/item/4242",
        text="vendor · 3 sellers · drops · up to 9.5% from 3 NPCs",
        template="vendor · {vendors} sellers · drops · up to {best} from "
                 "{drops} NPCs",
        queries=(
            _sql("vendors", ITEM_AVAILABILITY[0].format(item=4242)),
            _sql("drops", ITEM_AVAILABILITY[1].format(item=4242)),
            _sql("best", ITEM_AVAILABILITY[2].format(item=4242)),
        ),
        formats=(("vendors", "count"), ("drops", "count"), ("best", "percent")),
        build=PIN,
        why="a drop row with no recorded chance does not change the maximum",
    ),
    Claim(
        id="item/117/availability",
        page="/item/117",
        text="vendor · 2 sellers · crafted · found in 1 object · found in 1 container",
        template="vendor · {vendors} sellers · crafted · found in {objects} "
                 "object · found in {containers} container",
        queries=(
            _sql("vendors", ITEM_AVAILABILITY[0].format(item=117)),
            _sql("objects", "SELECT count(DISTINCT source_id) AS n FROM "
                            "item_sources WHERE item_id = 117 AND kind = 'object'"),
            _sql("containers", "SELECT count(DISTINCT source_id) AS n FROM "
                               "item_sources WHERE item_id = 117 AND kind = 'container'"),
        ),
        formats=(("vendors", "count"), ("objects", "count"),
                 ("containers", "count")),
        build=PIN,
        why="an item with no drop rows keeps the vendor, craft, object and "
            "container parts of the chip",
    ),
    Claim(
        id="item/117/sold-by",
        page="/item/117",
        text="Sold by (2)",
        template="Sold by ({vendors})",
        queries=(_sql("vendors", ITEM_AVAILABILITY[0].format(item=117)),),
        formats=(("vendors", "count"),),
        build=PIN,
        why="the vendor section's own count, the same number the chip prints",
    ),
    Claim(
        id="npc/5827/drops",
        page="/npc/5827",
        text="Drops (3)",
        template="Drops ({drops})",
        queries=(_sql("drops", "SELECT count(*) AS n FROM item_sources "
                               "WHERE kind = 'drop' AND source_id = 5827"),),
        formats=(("drops", "count"),),
        build=PIN,
        why="the loot table read in the NPC direction",
    ),
    Claim(
        id="npc/5827/quests",
        page="/npc/5827",
        text="Quests (1)",
        template="Quests ({quests})",
        queries=(_sql("quests", "SELECT count(*) AS n FROM r_quests "
                                "WHERE start_npc = 'Brontus' OR end_npc = 'Brontus'"),),
        formats=(("quests", "count"),),
        build=PIN,
        why="the quest join is the giver name the read model records, not an id",
    ),
    Claim(
        id="quest/868/objectives",
        page="/quest/868",
        text="Objectives (2)",
        template="Objectives ({objectives})",
        queries=(_sql("objectives", "SELECT count(*) AS n FROM r_quest_objectives "
                                    "WHERE quest_id = 868"),),
        formats=(("objectives", "count"),),
        build=PIN,
        why="the objective rows the read model stores, in their stored order",
    ),
    Claim(
        id="quest/868/rewards",
        page="/quest/868",
        text="Rewards (1)",
        template="Rewards ({rewards})",
        queries=(_sql("rewards", "SELECT count(*) AS n FROM r_quest_rewards "
                                 "WHERE quest_id = 868"),),
        formats=(("rewards", "count"),),
        build=PIN,
        why="the reward rows; an empty reward table prints an absence, not zero",
    ),
    Claim(
        id="quest/868/xp",
        page="/quest/868",
        text="Experience 3,450",
        template="Experience {xp}",
        queries=(_sql("xp", "SELECT xp AS n FROM r_quest_detail WHERE quest_id = 868"),),
        formats=(("xp", "count"),),
        build=PIN,
        why="the XP the read model pays, printed with its thousands separator",
    ),
    Claim(
        id="upload/limit",
        page="/upload",
        text="8,388,608 bytes",
        template="{bytes} bytes",
        queries=(_sql("bytes", "const:dump.MAX_UPLOAD_BYTES"),),
        formats=(("bytes", "count"),),
        build=PIN,
        why="the request cap is a code constant, not a data row: the page must "
            "print the same number the server enforces",
    ),
    Claim(
        id="item/4242/kb-build",
        page="/item/4242",
        text="knowledge base build 1.60.1.71139",
        template="knowledge base build {build}",
        queries=(_sql("build", "SELECT value AS n FROM read_model_meta "
                               "WHERE key = 'build'"),),
        formats=(("build", "text"),),
        build=PIN,
        why="the build the page says its numbers came from",
    ),
    Claim(
        id="quest/868/client-build",
        page="/quest/868",
        text="game client build 1.60.1.71139",
        template="game client build {build}",
        queries=(_sql("build", "SELECT value AS n FROM read_model_meta "
                               "WHERE key = 'client_build'"),),
        formats=(("build", "text"),),
        build=PIN,
        why="the client build the quest prose was read from",
    ),
)

    # /stats page claims - bare integers the page renders
    Claim(
        id="stats/items",
        page="/stats",
        text="15",
        template="{count}",
        queries=(_sql("count", "SELECT count(*) AS n FROM r_items"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Items table row count",
    ),
    Claim(
        id="stats/quests",
        page="/stats",
        text="3",
        template="{count}",
        queries=(_sql("count", "SELECT count(*) AS n FROM r_quests"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Quests table row count",
    ),
    Claim(
        id="stats/npcs",
        page="/stats",
        text="4",
        template="{count}",
        queries=(_sql("count", "SELECT count(*) AS n FROM r_npcs"),),
        formats=(("count", "count"),),
        build=PIN,
        why="NPCs table row count",
    ),
    Claim(
        id="stats/spells",
        page="/stats",
        text="12",
        template="{count}",
        queries=(_sql("count", "SELECT count(*) AS n FROM r_spells"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Spells table row count",
    ),
    Claim(
        id="stats/sets",
        page="/stats",
        text="4",
        template="{count}",
        queries=(_sql("count", "SELECT count(*) AS n FROM r_sets"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Sets table row count",
    ),
    Claim(
        id="stats/counts/items",
        page="/stats",
        text="15",
        template="{count}",
        queries=(_sql("count", "SELECT json_extract(counts, '$.items') FROM read_model_meta"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Items count from search.counts JSON",
    ),
    Claim(
        id="stats/counts/npcs",
        page="/stats",
        text="4",
        template="{count}",
        queries=(_sql("count", "SELECT json_extract(counts, '$.npcs') FROM read_model_meta"),),
        formats=(("count", "count"),),
        build=PIN,
        why="NPCs count from search.counts JSON",
    ),
    Claim(
        id="stats/counts/objectives",
        page="/stats",
        text="2",
        template="{count}",
        queries=(_sql("count", "SELECT json_extract(counts, '$.objectives') FROM read_model_meta"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Objectives count from search.counts JSON",
    ),
    Claim(
        id="stats/counts/quests",
        page="/stats",
        text="3",
        template="{count}",
        queries=(_sql("count", "SELECT json_extract(counts, '$.quests') FROM read_model_meta"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Quests count from search.counts JSON",
    ),
    Claim(
        id="stats/counts/rewards",
        page="/stats",
        text="2",
        template="{count}",
        queries=(_sql("count", "SELECT json_extract(counts, '$.rewards') FROM read_model_meta"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Rewards count from search.counts JSON",
    ),
    Claim(
        id="stats/counts/sets",
        page="/stats",
        text="4",
        template="{count}",
        queries=(_sql("count", "SELECT json_extract(counts, '$.sets') FROM read_model_meta"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Sets count from search.counts JSON",
    ),
    Claim(
        id="stats/counts/spells",
        page="/stats",
        text="12",
        template="{count}",
        queries=(_sql("count", "SELECT json_extract(counts, '$.spells') FROM read_model_meta"),),
        formats=(("count", "count"),),
        build=PIN,
        why="Spells count from search.counts JSON",
    ),


# Pages this gate renders and scans. A page in scope is a page whose numbers
# are claims: they are computed from the read model at request time, so a moved
# join moves them. A page that only echoes a row is here because its counts are
# computed too (`Sold by (2)`), and a page with no numbers is here so a number
# added later cannot arrive unnoticed.
SCANNED_PAGES = (
    "/",
    "/set/1",
    "/set/9001",
    "/set/9002",
    "/item/868",
    "/item/4242",
    "/item/117",
    "/npc/5827",
    "/quest/868",
    "/gaps",
    "/how",
    "/about",
    "/thanks",
    "/roadmap",
    "/addon",
    "/upload",
    "/stats",
)

# Pages this gate does not scan, and why. A page leaves this map by gaining a
# claim table worth recomputing; it does not leave by being inconvenient.
OUT_OF_SCOPE = {
    "/timeline": "renders the committed timeline document (wow-timeline/data); "
                 "its counts are that ledger's own row data, pinned by "
                 "wow-timeline/tests/test_ledger.py and not computed from the "
                 "read model",
    "/talents": "renders the client's talent document (wow-talents/data); its "
                "numbers are that document's rows and its own producer pins "
                "them, so a read-model query would be a second, weaker source",
    "/pulse": "renders the committed loop artefact (wow-site/data/loop.json); "
              "its counts are the torture ledger, the run files and the board, "
              "and testing/loop_export.py --verify recomputes every one of "
              "them against those sources",
}

# Numbers on an in-scope page that are data a reader can trace to a row, stated
# per page so a new number cannot hide behind a broad pattern.
ALLOW = {
    "/gaps": (
        ("1,161",
         "a prose constant in wow-site/content/gaps.toml: the client export's "
         "table count, measured on an install; the export is not a CI input"),
    ),
}


# ---------------------------------------------------------------- helpers

CLAIM_LIKE = re.compile(
    r"(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?%|\d[\d,]* of \d[\d,]*)"
    r"(?![\w])"
)
SECTION = re.compile(
    r'<section class="results-block">(.*?)</section>', re.S
)
HEADING = re.compile(r"<h2>(.*?)</h2>", re.S)
TBODY_ROWS = re.compile(r"<tbody>(.*?)</tbody>", re.S)
TABLE_ROW = re.compile(r"<tr\b", re.I)
COUNTED_HEADING = re.compile(r"^(.*?)\s*\((\d[\d,]*)\)$")
RATIO_OF = re.compile(
    r"(?<![\w.,])(\d[\d,]*)\s+of\s+(\d[\d,]*)\b[^.%]{0,40}?(\d+(?:\.\d+)?)%"
)
RATIO_SLASH = re.compile(
    r"(?<![\w.,])(\d[\d,]*)\s*/\s*(\d[\d,]*)\b[^.%]{0,20}?(\d+(?:\.\d+)?)%"
)


def percent(chance):
    """`view.percent`'s rendering, exactly: `%g`, an empty cell for no chance."""
    if chance in (None, ""):
        return ""
    value = float(chance)
    if value == 0:
        return "0%"
    return f"{value:g}%"


def page_text(body):
    """The visible text of a rendered page: tags and scripts become whitespace.

    Claim text is matched here, not against the HTML, because the claim is what
    a visitor reads. Cells join with a space so `Experience` and `3,450` stay
    adjacent and a table row cannot fake a sentence.
    """
    if isinstance(body, bytes):
        text = body.decode("utf-8", "replace")
    else:
        text = str(body)
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_module.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _format(kind, value):
    if kind == "count":
        if value is None:
            raise ValueError("no value to count")
        return f"{int(value):,}"
    if kind == "percent":
        if value is None:
            raise ValueError("no value to render as a percentage")
        return percent(value)
    if kind == "piece_count":
        try:
            ids = json.loads(value or "[]")
        except (TypeError, ValueError):
            raise ValueError(f"piece list is not JSON: {value!r}")
        if not isinstance(ids, list):
            raise ValueError(f"piece list is not an array: {value!r}")
        ordered = []
        for raw in ids:
            try:
                ident = int(raw)
            except (TypeError, ValueError):
                continue
            if ident not in ordered:
                ordered.append(ident)
        return str(len(ordered))
    if kind == "text":
        return "" if value is None else str(value)
    raise ValueError(f"unknown format {kind!r}")


def _constant(module_dir, spec):
    """A module constant named `const:module.NAME`, read without the server."""
    path, _, name = spec.partition(":")
    module_name, _, attribute = path.partition(".")
    if not module_name or not attribute:
        raise ValueError(f"constant spec {spec!r} is not const:module.NAME")
    sys.path.insert(0, str(module_dir))
    try:
        module = __import__(module_name)
    finally:
        sys.path.remove(str(module_dir))
    return getattr(module, attribute)


class Recomputation:
    """One claim's values, rendered, with the SQL it read them from."""

    def __init__(self, claim, conn, module_dir):
        self.claim = claim
        self.values = {}
        for field, statement in claim.queries:
            if statement.startswith("const:"):
                self.values[field] = _constant(module_dir,
                                               statement[len("const:"):])
                continue
            row = conn.execute(statement).fetchone()
            if row is None:
                raise ValueError(f"query for {field!r} returned no row")
            self.values[field] = row[0]
        rendered = dict(self.values)
        for field, kind in claim.formats:
            rendered[field] = _format(kind, self.values[field])
        self.rendered = claim.template.format(**rendered)


def _meta(conn, key):
    try:
        row = conn.execute(
            "SELECT value FROM read_model_meta WHERE key = ?", (key,)
        ).fetchone()
    except sqlite3.Error:
        return ""
    return row[0] if row else ""


def check_pin(conn, claims, client_fixture):
    """The build the claims were measured against, from every place that states it."""
    findings = []
    for key in ("build", "client_build"):
        value = _meta(conn, key)
        if value != PIN:
            findings.append((
                "pin", f"read_model_meta.{key}",
                f"is {value!r}; the claim table pins {PIN!r}. Rebuild against "
                f"{PIN!r} or re-measure every claim and move the pin with it",
            ))
    for claim in claims:
        if claim.build != PIN:
            findings.append((
                "pin", claim.id,
                f"names build {claim.build!r}, the gate pins {PIN!r}",
            ))
    source = Path(client_fixture) / "read" / PIN / "source.json"
    if not source.is_file():
        findings.append((
            "pin", f"client fixture {PIN}",
            f"there is no {source} — the claims pin a build this tree does "
            f"not carry as a fixture",
        ))
    else:
        try:
            stated = json.loads(source.read_text(encoding="utf-8")).get("build")
        except (OSError, ValueError) as error:
            findings.append(("pin", str(source), f"cannot be read: {error}"))
            stated = None
        if stated is not None and stated != PIN:
            findings.append((
                "pin", str(source),
                f"says build {stated!r}; the claim table pins {PIN!r}",
            ))
    return findings


def check_claims(pages, claims, conn, module_dir):
    """Every claim: the page carries its pinned text, and the SQL renders it."""
    findings = []
    for claim in claims:
        text = pages.get(claim.page)
        if text is None:
            findings.append((
                "claim", claim.id,
                f"page {claim.page} was not rendered, so its number cannot be checked",
            ))
            continue
        if claim.text not in text:
            anchor = text.find(claim.text[:14])
            now = (text[anchor:anchor + len(claim.text) + 60]
                   if anchor != -1 else "")
            findings.append((
                "claim", claim.id,
                f"page {claim.page} does not carry the pinned string "
                f"{claim.text!r}; it now reads {now!r} — re-measure the claim "
                f"and move the pin in the same change, or repair the page",
            ))
            continue
        try:
            rendered = Recomputation(claim, conn, module_dir).rendered
        except (sqlite3.Error, ValueError, ImportError) as error:
            findings.append(("claim", claim.id, f"cannot recompute: {error}"))
            continue
        if rendered != claim.text:
            findings.append((
                "claim", claim.id,
                f"pinned {claim.text!r}, recomputed {rendered!r} from its own "
                f"SQL — the build moved a number the page still prints",
            ))
    return findings


def check_sums(pages, bodies):
    """A printed count must match the rows printed under it, on the same page."""
    findings = []
    for page, text in pages.items():
        # The HTML, not the flat text: a section's rows are a structure.
        body = bodies.get(page) or ""
        sections = {}
        for section in SECTION.finditer(body):
            inner = section.group(1)
            heading = HEADING.search(inner)
            if not heading:
                continue
            title = html_module.unescape(re.sub(r"<[^>]+>", "", heading.group(1))).strip()
            counted = COUNTED_HEADING.match(title)
            if not counted:
                continue
            tbody = TBODY_ROWS.search(inner)
            rows = len(TABLE_ROW.findall(tbody.group(1))) if tbody else 0
            sections[counted.group(1).strip()] = (int(counted.group(2).replace(",", "")), rows)
            if int(counted.group(2).replace(",", "")) != rows:
                findings.append((
                    "sum", page,
                    f"heading {title!r} names {counted.group(2)} rows; the table "
                    f"under it draws {rows}",
                ))
        # The availability chip states the same counts the sections draw. A chip
        # that says three sellers over two rows is the defect this half catches.
        for pattern, section_name, what in (
            (r"vendor · (\d[\d,]*) sellers?", "Sold by", "seller"),
            (r"from (\d[\d,]*) NPCs?", "Dropped by", "drop NPC"),
            (r"found in (\d[\d,]*) object", "Found in objects", "object"),
            (r"found in (\d[\d,]*) container", "Found in containers", "container"),
        ):
            match = re.search(pattern, text)
            if not match or section_name not in sections:
                continue
            claimed = int(match.group(1).replace(",", ""))
            rows = sections[section_name][1]
            if claimed != rows:
                findings.append((
                    "sum", page,
                    f"the availability chip says {claimed} {what}(s); the "
                    f"{section_name!r} table draws {rows} row(s)",
                ))
        for pattern in (RATIO_OF, RATIO_SLASH):
            for match in pattern.finditer(text):
                numerator = int(match.group(1).replace(",", ""))
                denominator = int(match.group(2).replace(",", ""))
                printed = match.group(3)
                if not denominator:
                    findings.append(("sum", page,
                                     f"{match.group(0)!r} divides by zero"))
                    continue
                decimals = len(printed.partition(".")[2])
                expected = round(numerator * 100 / denominator, decimals)
                if abs(expected - float(printed)) > 10 ** -decimals:
                    findings.append((
                        "sum", page,
                        f"{match.group(0)!r} does not compute: {numerator} of "
                        f"{denominator} is {expected}% to {decimals} decimals",
                    ))
    return findings


def _attributed(position, spans):
    return any(start <= position < end for start, end in spans)


def _claim_spans(page, text, claims):
    spans = []
    for claim in claims:
        if claim.page != page:
            continue
        start = text.find(claim.text)
        while start != -1:
            spans.append((start, start + len(claim.text)))
            start = text.find(claim.text, start + 1)
    return spans


def _chance_allows(conn, page, value):
    """Is this percentage a drop row's own `chance`, printed on this page?

    The item card and the NPC loot table print a row's chance exactly as that
    row stores it (two renderings, `%g` and two decimals), so the value is
    provable: if no row carries it, the page invented it.
    """
    if page.startswith("/item/"):
        statement = ("SELECT chance FROM item_sources WHERE item_id = ? "
                     "AND kind = 'drop'")
        key = int(page.rsplit("/", 1)[1])
    elif page.startswith("/npc/"):
        statement = ("SELECT chance FROM item_sources WHERE source_id = ? "
                     "AND kind = 'drop'")
        key = int(page.rsplit("/", 1)[1])
    else:
        return None
    try:
        rows = conn.execute(statement, (key,)).fetchall()
    except sqlite3.Error:
        return None
    for (chance,) in rows:
        if chance is None:
            continue
        if percent(chance) == value or f"{float(chance):.2f}%" == value:
            return ("a drop row's own `chance` for this page's subject, printed "
                    "once per source; the aggregate is the availability claim")
    return None


def check_coverage(pages, claims, conn):
    """No claim-like number on a seeded page without a claim or a stated reason.

    Three shapes are scanned: a percentage, a thousands-separated count and
    `N of M`. A bare integer is a row's own field (an item level, an id, a
    level band), so it is not a claim here; the shapes that are scanned are the
    ones an aggregate moves while every rendered row stays put.
    """
    findings = []
    by_page = {}
    for claim in claims:
        by_page.setdefault(claim.page, []).append(claim)
    for page, text in pages.items():
        spans = _claim_spans(page, text, by_page.get(page, ()))
        for match in CLAIM_LIKE.finditer(text):
            if _attributed(match.start(), spans):
                continue
            token = match.group(0)
            allowed = None
            for known, reason in ALLOW.get(page, ()):
                if known == token:
                    allowed = reason
                    break
            if allowed is None and token.endswith("%"):
                allowed = _chance_allows(conn, page, token)
            if allowed is not None:
                continue
            context = text[max(0, match.start() - 60):match.end() + 40]
            findings.append((
                "coverage", page,
                f"{token!r} is not attributed to a claim or an allowlist "
                f"entry (…) {context.strip()} (…)",
            ))
    return findings


# ---------------------------------------------------------------- the run

def _table_findings(claims):
    """The table is data too: an id, a page or a field set can be wrong."""
    findings = []
    seen = set()
    for claim in claims:
        if claim.id in seen:
            findings.append(("claim", claim.id,
                             "the claim table names this id twice"))
        seen.add(claim.id)
        if claim.page in OUT_OF_SCOPE:
            findings.append(("claim", claim.id,
                             f"page {claim.page} is declared out of scope, so a "
                             f"claim on it would never be scanned"))
        if claim.page not in SCANNED_PAGES:
            findings.append(("claim", claim.id,
                             f"page {claim.page} is not in SCANNED_PAGES, so "
                             f"its pinned text would never be checked"))
        if {name for name, _ in claim.queries} != {name for name, _ in claim.formats}:
            findings.append(("claim", claim.id,
                             "every query needs a format, and every format a query"))
    return findings


def check(ctx):
    """Run every rule against an already-loaded site context; return findings."""
    conn = sqlite3.connect(f"file:{ctx.read_db}?mode=ro", uri=True)
    try:
        claims = CLAIMS
        findings = _table_findings(claims)
        findings += check_pin(conn, claims, ctx.client_fixture)
        if findings:
            # A pinned build that moved is not recomputed against: the claims
            # would be re-measured silently and pass under a stale pin.
            return findings
        pages, bodies = {}, {}
        for page in SCANNED_PAGES:
            status, _, body, _ = ctx.server.respond(page, {}, ctx.read_db, ctx.read_db)
            if status != 200:
                findings.append(("claim", page,
                                 f"the seeded page answered {status}, not 200"))
                continue
            bodies[page] = body.decode("utf-8", "replace")
            pages[page] = page_text(body)
        findings += check_claims(pages, claims, conn, ctx.module_dir)
        findings += check_sums(pages, bodies)
        findings += check_coverage(pages, claims, conn)
        return findings
    finally:
        conn.close()


def claim_table_rows(ctx):
    """The verified table: id, page, the pinned text, the SQL, the build."""
    conn = sqlite3.connect(f"file:{ctx.read_db}?mode=ro", uri=True)
    rows = []
    try:
        for claim in CLAIMS:
            statement = "; ".join(f"{name}: {sql}" for name, sql in claim.queries)
            rows.append({
                "id": claim.id,
                "page": claim.page,
                "text": claim.text,
                "build": claim.build,
                "sql": statement,
                "recomputed": Recomputation(claim, conn, ctx.module_dir).rendered,
            })
    finally:
        conn.close()
    return rows


def report(ctx, findings, as_json=False):
    if as_json:
        payload = {
            "ok": not findings,
            "build": PIN,
            "claims": claim_table_rows(ctx) if not findings else [],
            "out_of_scope": [{"page": page, "reason": reason}
                             for page, reason in OUT_OF_SCOPE.items()],
            "findings": [{"rule": rule, "where": where, "detail": detail}
                         for rule, where, detail in findings],
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0 if not findings else 1
    if findings:
        for rule, where, detail in findings:
            print(f"FAIL {rule}: {where}: {detail}")
        print(f"FAIL numbers — {len(findings)} finding(s) against build {PIN}")
        return 1
    rows = claim_table_rows(ctx)
    width_id = max(len(row["id"]) for row in rows)
    for row in rows:
        print(f"{row['id']:<{width_id}}  {row['page']:<12}  {row['build']:<14}  "
              f"{row['text']}")
        print(f"{'':<{width_id}}  {'':<12}  {'SQL':<14}  {row['sql']}")
    for page, reason in OUT_OF_SCOPE.items():
        print(f"not scanned: {page} — {reason}")
    print(f"PASS numbers — {len(rows)} claim(s) over {len(SCANNED_PAGES)} seeded "
          f"page(s), build {PIN}; every claim recomputed from its own SQL")
    return 0


# ---------------------------------------------------------------- context

def _with_fixture_home(arguments, run):
    """Render against a home composed from the committed fixtures, like site_gates.

    The item page reads its client facts through `client_items.py`, which
    resolves the export from `NOTTHOTT_HOME`. A checkout has no install, so the
    gate hands the renderer a small tree built from `testing/fixtures` and
    restores whatever the caller had afterwards.
    """
    pinned_home = os.environ.get("NOTTHOTT_HOME")
    pinned_avatars = os.environ.get("NOTTHOTT_AVATARS")
    if pinned_home and pinned_avatars:
        return run(arguments)
    import site_gates as sg
    root = tempfile.mkdtemp(prefix="numbers-gate-home-")
    cold = tempfile.mkdtemp(prefix="numbers-gate-cold-avatars-")
    try:
        if not pinned_home:
            os.environ["NOTTHOTT_HOME"] = str(
                sg._fixture_home(Path(root), Path(arguments.client_fixture))
            )
        if not pinned_avatars:
            os.environ["NOTTHOTT_AVATARS"] = cold
        return run(arguments)
    finally:
        for key, pinned in (("NOTTHOTT_HOME", pinned_home),
                            ("NOTTHOTT_AVATARS", pinned_avatars)):
            if pinned is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = pinned
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(cold, ignore_errors=True)


def load_context(args):
    import site_gates as sg
    return sg.load_context(args.module_dir, args.fixture,
                           client_fixture=args.client_fixture)


# ---------------------------------------------------------------- self-test

def _run_child(args, rule):
    command = [sys.executable, str(Path(__file__).resolve()),
               "--module-dir", str(args.module_dir),
               "--fixture", str(args.fixture),
               "--client-fixture", str(args.client_fixture),
               "--only", rule]
    if getattr(args, "read_db", None):
        command += ["--read-db", str(args.read_db)]
    done = subprocess.run(command, capture_output=True, text=True)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def _plant(module_copy, filename, old, new):
    path = Path(module_copy) / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect, {filename} changed: {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def self_test(args):
    """One planted defect per rule; each must go red naming its own reason."""
    failures = 0
    canaries = []

    def expect_red(label, rule, code, output, needle):
        nonlocal failures
        canaries.append(label)
        if code == 0:
            failures += 1
            print(f"FAIL {label}: exit 0, the gate did not catch it")
        elif f"FAIL {rule}:" not in output:
            failures += 1
            print(f"FAIL {label}: red for the wrong reason")
            print(output.strip()[:600])
        elif needle not in output:
            failures += 1
            print(f"FAIL {label}: red, but does not name {needle!r}")
            print(output.strip()[:600])
        else:
            print(f"PASS {label}: {rule} went red naming {needle!r}")

    with tempfile.TemporaryDirectory(prefix="numbers-gate-selftest-") as tmp:
        tmp = Path(tmp)

        # 1. A count that moves by one: the footer count the read model records
        #    is one lower than the table it describes.
        module_copy = tmp / "module-count"
        shutil.copytree(Path(args.module_dir), module_copy)
        _plant(module_copy, "search.py",
               '        return json.loads(row["value"])',
               '        data = json.loads(row["value"])\n'
               '        data["items"] = data.get("items", 0) - 1\n'
               '        return data')
        child = argparse.Namespace(module_dir=module_copy, fixture=args.fixture,
                                   client_fixture=args.client_fixture, read_db=None)
        code, output = _run_child(child, "claim")
        expect_red("count-moves-by-one canary", "claim", code, output,
                   "home/read-model")

        # 2. An unattributed percentage on a seeded page: the footer grows a
        #    claim nobody froze.
        module_copy = tmp / "module-percent"
        shutil.copytree(Path(args.module_dir), module_copy)
        _plant(module_copy, "view.py",
               '    lines.append(\n        "Data from the WoW Forever database.',
               '    lines.insert(0, "99% of items are cached.")\n'
               '    lines.append(\n        "Data from the WoW Forever database.')
        child = argparse.Namespace(module_dir=module_copy, fixture=args.fixture,
                                   client_fixture=args.client_fixture, read_db=None)
        code, output = _run_child(child, "coverage")
        expect_red("unattributed-percentage canary", "coverage", code, output,
                   "'99%'")

        # 3. A parts-sum that no longer adds up: a set's heading names one more
        #    piece than its table draws.
        module_copy = tmp / "module-sum"
        shutil.copytree(Path(args.module_dir), module_copy)
        _plant(module_copy, "view.py",
               'f"Pieces ({len(pieces)})"',
               'f"Pieces ({len(pieces) + 1})"')
        child = argparse.Namespace(module_dir=module_copy, fixture=args.fixture,
                                   client_fixture=args.client_fixture, read_db=None)
        code, output = _run_child(child, "sum")
        expect_red("parts-sum canary", "sum", code, output, "Pieces (7)")

        # 3b. A percentage that does not compute from the fraction printed
        #     beside it: 7,322 of 10,118 is 72.4%, not 73.4%.
        module_copy = tmp / "module-ratio"
        shutil.copytree(Path(args.module_dir), module_copy)
        _plant(module_copy, "view.py",
               '    lines.append(\n        "Data from the WoW Forever database.',
               '    lines.insert(0, "7,322 of 10,118 items are placed (73.4%).")\n'
               '    lines.append(\n        "Data from the WoW Forever database.')
        child = argparse.Namespace(module_dir=module_copy, fixture=args.fixture,
                                   client_fixture=args.client_fixture, read_db=None)
        code, output = _run_child(child, "sum")
        expect_red("ratio-arithmetic canary", "sum", code, output,
                   "does not compute")

        # 4. A build bump under an old pin: the copy says 71140, the claims say
        #    71139, and the gate must refuse rather than recompute silently.
        fixture_copy = tmp / "fixture-build"
        shutil.copytree(Path(args.fixture), fixture_copy)
        conn = sqlite3.connect(str(fixture_copy / "read.db"))
        try:
            conn.execute("UPDATE read_model_meta SET value = '1.60.1.71140' "
                         "WHERE key = 'build'")
            conn.commit()
        finally:
            conn.close()
        child = argparse.Namespace(module_dir=args.module_dir,
                                   fixture=fixture_copy,
                                   client_fixture=args.client_fixture, read_db=None)
        code, output = _run_child(child, "pin")
        expect_red("build-pin canary", "pin", code, output,
                   "read_model_meta.build")

    if failures:
        print(f"FAIL self-test — {failures} canary(ies) did not go red for their reason")
        return 1
    print(f"PASS self-test: every planted defect failed its rule ({len(canaries)})")
    return 0


# ---------------------------------------------------------------- main

def parse_args(argv):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--module-dir", default=str(DEFAULT_MODULE))
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--client-fixture", default=str(DEFAULT_CLIENT_FIXTURE))
    parser.add_argument("--read-db", default="",
                        help="override the read model (the default is <fixture>/read.db)")
    parser.add_argument("--only", default="",
                        help="comma-separated rules: " + ", ".join(RULES))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test(args)
    return _with_fixture_home(args, _run)


def _run(args):
    try:
        ctx = load_context(args)
    except Exception:
        print("FAIL usage: the site context could not be loaded")
        traceback.print_exc()
        return 2
    read_db = Path(args.read_db) if args.read_db else Path(args.fixture) / "read.db"
    if not read_db.is_file():
        print(f"FAIL usage: no read model at {read_db}")
        return 2
    ctx.read_db = read_db
    selected = {name.strip() for name in args.only.split(",") if name.strip()}
    unknown = selected - set(RULES)
    if unknown:
        print(f"FAIL usage: unknown rule(s) {sorted(unknown)}; the rules are "
              f"{', '.join(RULES)}")
        return 2
    findings = check(ctx)
    if selected:
        # A pin failure is never filtered: it makes every other answer untrue.
        findings = [finding for finding in findings
                    if finding[0] in selected or finding[0] == "pin"]
    return report(ctx, findings, as_json=args.json)


if __name__ == "__main__":
    sys.exit(main())
