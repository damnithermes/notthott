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
     python3 testing/numbers_gate.py --verify-anchor     (pins derived from this
                                                          data, not typed)
     python3 testing/numbers_gate.py --anchor-self-test  (the defects
                                                          --verify-anchor must catch)

--verify-anchor is the mirror of --provenance-anchor: that lane proves data
against committed pins; this proves the pins were derived from this data. It
re-derives the pin document through the same function that backs
--record-anchor (one derivation, no second table list), compares it
byte-for-byte with the blob committed at HEAD -- read with `git show`, never
the working file -- and recomputes every sha256-mode pin with a raw hashlib
pass over the file bytes that is deliberately independent of the derivation.
That second implementation is the point, not duplication to be deleted: it
answers "is the pin the hash of this file?" without going through the
recorder's arithmetic (docs/data-contract.md promise 2; card t_d775002d).
"""

from __future__ import annotations

import argparse
import contextlib
import html as html_module
import io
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
DEFAULT_LIVE_READ_DB = (
    ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db" / "wow_read.db"
)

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
    # /stats page claims against the committed fixture (every rendered row,
    # labeled — no bare integers, no colliding "{count}", consistent AS n).
    # Records (5)
    Claim(
        id="stats/records/items",
        page="/stats",
        text="Items 15",
        template="Items {items}",
        queries=(_sql("items", "SELECT COUNT(*) AS n FROM r_items"),),
        formats=(("items", "int"),),
        build=PIN,
        why="/stats Records table: total rows in r_items",
    ),
    Claim(
        id="stats/records/quests",
        page="/stats",
        text="Quests 3",
        template="Quests {quests}",
        queries=(_sql("quests", "SELECT COUNT(*) AS n FROM r_quests"),),
        formats=(("quests", "int"),),
        build=PIN,
        why="/stats Records table: total rows in r_quests",
    ),
    Claim(
        id="stats/records/npcs",
        page="/stats",
        text="NPCs 4",
        template="NPCs {npcs}",
        queries=(_sql("npcs", "SELECT COUNT(*) AS n FROM r_npcs"),),
        formats=(("npcs", "int"),),
        build=PIN,
        why="/stats Records table: total rows in r_npcs",
    ),
    Claim(
        id="stats/records/spells",
        page="/stats",
        text="Spells 12",
        template="Spells {spells}",
        queries=(_sql("spells", "SELECT COUNT(*) AS n FROM r_spells"),),
        formats=(("spells", "int"),),
        build=PIN,
        why="/stats Records table: total rows in r_spells",
    ),
    Claim(
        id="stats/records/sets",
        page="/stats",
        text="Sets 4",
        template="Sets {sets}",
        queries=(_sql("sets", "SELECT COUNT(*) AS n FROM r_sets"),),
        formats=(("sets", "int"),),
        build=PIN,
        why="/stats Records table: total rows in r_sets",
    ),
    # Item quality (6 groups present in fixture)
    Claim(
        id="stats/quality/rare",
        page="/stats",
        text="Rare 5",
        template="Rare {rare}",
        queries=(_sql("rare", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 3"),),
        formats=(("rare", "int"),),
        build=PIN,
        why="/stats Item quality: Rare (quality = 3)",
    ),
    Claim(
        id="stats/quality/common",
        page="/stats",
        text="Common 2",
        template="Common {common}",
        queries=(_sql("common", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 1"),),
        formats=(("common", "int"),),
        build=PIN,
        why="/stats Item quality: Common (quality = 1)",
    ),
    Claim(
        id="stats/quality/epic",
        page="/stats",
        text="Epic 2",
        template="Epic {epic}",
        queries=(_sql("epic", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 4"),),
        formats=(("epic", "int"),),
        build=PIN,
        why="/stats Item quality: Epic (quality = 4)",
    ),
    Claim(
        id="stats/quality/legendary",
        page="/stats",
        text="Legendary 2",
        template="Legendary {legendary}",
        queries=(_sql("legendary", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 5"),),
        formats=(("legendary", "int"),),
        build=PIN,
        why="/stats Item quality: Legendary (quality = 5)",
    ),
    Claim(
        id="stats/quality/not-recorded",
        page="/stats",
        text="quality not recorded 2",
        template="quality not recorded {unrecorded}",
        queries=(_sql("unrecorded", "SELECT COUNT(*) AS n FROM r_items WHERE quality IS NULL"),),
        formats=(("unrecorded", "int"),),
        build=PIN,
        why="/stats Item quality: unrecorded (quality IS NULL)",
    ),
    Claim(
        id="stats/quality/uncommon",
        page="/stats",
        text="Uncommon 2",
        template="Uncommon {uncommon}",
        queries=(_sql("uncommon", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 2"),),
        formats=(("uncommon", "int"),),
        build=PIN,
        why="/stats Item quality: Uncommon (quality = 2)",
    ),
    # Item classes (5 groups present in fixture)
    Claim(
        id="stats/item-class/armor",
        page="/stats",
        text="Armor 7",
        template="Armor {armor}",
        queries=(_sql("armor", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Armor'"),),
        formats=(("armor", "int"),),
        build=PIN,
        why="/stats Item classes: Armor",
    ),
    Claim(
        id="stats/item-class/weapon",
        page="/stats",
        text="Weapon 4",
        template="Weapon {weapon}",
        queries=(_sql("weapon", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Weapon'"),),
        formats=(("weapon", "int"),),
        build=PIN,
        why="/stats Item classes: Weapon",
    ),
    Claim(
        id="stats/item-class/not-recorded",
        page="/stats",
        text="item class not recorded 2",
        template="item class not recorded {unrecorded}",
        queries=(_sql("unrecorded", "SELECT COUNT(*) AS n FROM r_items WHERE item_class IS NULL OR item_class = ''"),),
        formats=(("unrecorded", "int"),),
        build=PIN,
        why="/stats Item classes: unrecorded (item_class IS NULL or empty)",
    ),
    Claim(
        id="stats/item-class/consumable",
        page="/stats",
        text="Consumable 1",
        template="Consumable {consumable}",
        queries=(_sql("consumable", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Consumable'"),),
        formats=(("consumable", "int"),),
        build=PIN,
        why="/stats Item classes: Consumable",
    ),
    Claim(
        id="stats/item-class/quest",
        page="/stats",
        text="Quest 1",
        template="Quest {quest}",
        queries=(_sql("quest", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Quest'"),),
        formats=(("quest", "int"),),
        build=PIN,
        why="/stats Item classes: Quest",
    ),
    # Coverage (3)
    Claim(
        id="stats/coverage/sell-price-recorded",
        page="/stats",
        text="Items with a recorded sell price 13",
        template="Items with a recorded sell price {priced}",
        queries=(_sql("priced", "SELECT COUNT(sell_price_copper) AS n FROM r_items"),),
        formats=(("priced", "int"),),
        build=PIN,
        why="/stats Coverage: items with a non-null sell_price_copper",
    ),
    Claim(
        id="stats/coverage/sell-price-unrecorded",
        page="/stats",
        text="Items with no recorded sell price 2",
        template="Items with no recorded sell price {unpriced}",
        queries=(_sql("unpriced", "SELECT COUNT(*) - COUNT(sell_price_copper) AS n FROM r_items"),),
        formats=(("unpriced", "int"),),
        build=PIN,
        why="/stats Coverage: items with NULL sell_price_copper",
    ),
    Claim(
        id="stats/coverage/starts-quest",
        page="/stats",
        text="Items that start a quest 0",
        template="Items that start a quest {starts_quest}",
        queries=(_sql("starts_quest", "SELECT COUNT(starts_quest) AS n FROM r_items"),),
        formats=(("starts_quest", "int"),),
        build=PIN,
        why="/stats Coverage: items with a non-null starts_quest",
    ),
    # Sets by profession (2 groups present in fixture)
    Claim(
        id="stats/sets-by-profession/not-recorded",
        page="/stats",
        text="profession not recorded 3",
        template="profession not recorded {unrecorded}",
        queries=(_sql("unrecorded", "SELECT COUNT(*) AS n FROM r_sets WHERE profession IS NULL OR profession = ''"),),
        formats=(("unrecorded", "int"),),
        build=PIN,
        why="/stats Sets by profession: unrecorded (profession IS NULL or empty)",
    ),
    Claim(
        id="stats/sets-by-profession/tailoring",
        page="/stats",
        text="Tailoring 1",
        template="Tailoring {tailoring}",
        queries=(_sql("tailoring", "SELECT COUNT(*) AS n FROM r_sets WHERE profession = 'Tailoring'"),),
        formats=(("tailoring", "int"),),
        build=PIN,
        why="/stats Sets by profession: Tailoring",
    ),
)

# All 34 /stats figures published from the live read model (build 1.60.1.71139):
# Records (5) + Item quality (9) + Item classes (13) + Coverage (3) +
# Sets by profession (4) = 34 labeled claims. Verified with `--live-stats`.
LIVE_STATS_CLAIMS: tuple[Claim, ...] = (
    # Records (5)
    Claim(
        id="stats/records/items",
        page="/stats",
        text="Items 32011",
        template="Items {items}",
        queries=(_sql("items", "SELECT COUNT(*) AS n FROM r_items"),),
        formats=(("items", "int"),),
        build=PIN,
        why="live /stats Records: total rows in r_items",
    ),
    Claim(
        id="stats/records/quests",
        page="/stats",
        text="Quests 6142",
        template="Quests {quests}",
        queries=(_sql("quests", "SELECT COUNT(*) AS n FROM r_quests"),),
        formats=(("quests", "int"),),
        build=PIN,
        why="live /stats Records: total rows in r_quests",
    ),
    Claim(
        id="stats/records/npcs",
        page="/stats",
        text="NPCs 10118",
        template="NPCs {npcs}",
        queries=(_sql("npcs", "SELECT COUNT(*) AS n FROM r_npcs"),),
        formats=(("npcs", "int"),),
        build=PIN,
        why="live /stats Records: total rows in r_npcs",
    ),
    Claim(
        id="stats/records/spells",
        page="/stats",
        text="Spells 32498",
        template="Spells {spells}",
        queries=(_sql("spells", "SELECT COUNT(*) AS n FROM r_spells"),),
        formats=(("spells", "int"),),
        build=PIN,
        why="live /stats Records: total rows in r_spells",
    ),
    Claim(
        id="stats/records/sets",
        page="/stats",
        text="Sets 545",
        template="Sets {sets}",
        queries=(_sql("sets", "SELECT COUNT(*) AS n FROM r_sets"),),
        formats=(("sets", "int"),),
        build=PIN,
        why="live /stats Records: total rows in r_sets",
    ),
    # Item quality (9)
    Claim(
        id="stats/quality/common",
        page="/stats",
        text="Common 9384",
        template="Common {common}",
        queries=(_sql("common", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 1"),),
        formats=(("common", "int"),),
        build=PIN,
        why="live /stats Item quality: Common (quality = 1)",
    ),
    Claim(
        id="stats/quality/not-recorded",
        page="/stats",
        text="quality not recorded 7500",
        template="quality not recorded {unrecorded}",
        queries=(_sql("unrecorded", "SELECT COUNT(*) AS n FROM r_items WHERE quality IS NULL"),),
        formats=(("unrecorded", "int"),),
        build=PIN,
        why="live /stats Item quality: unrecorded (quality IS NULL)",
    ),
    Claim(
        id="stats/quality/uncommon",
        page="/stats",
        text="Uncommon 6880",
        template="Uncommon {uncommon}",
        queries=(_sql("uncommon", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 2"),),
        formats=(("uncommon", "int"),),
        build=PIN,
        why="live /stats Item quality: Uncommon (quality = 2)",
    ),
    Claim(
        id="stats/quality/rare",
        page="/stats",
        text="Rare 4365",
        template="Rare {rare}",
        queries=(_sql("rare", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 3"),),
        formats=(("rare", "int"),),
        build=PIN,
        why="live /stats Item quality: Rare (quality = 3)",
    ),
    Claim(
        id="stats/quality/epic",
        page="/stats",
        text="Epic 2248",
        template="Epic {epic}",
        queries=(_sql("epic", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 4"),),
        formats=(("epic", "int"),),
        build=PIN,
        why="live /stats Item quality: Epic (quality = 4)",
    ),
    Claim(
        id="stats/quality/poor",
        page="/stats",
        text="Poor 1575",
        template="Poor {poor}",
        queries=(_sql("poor", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 0"),),
        formats=(("poor", "int"),),
        build=PIN,
        why="live /stats Item quality: Poor (quality = 0)",
    ),
    Claim(
        id="stats/quality/legendary",
        page="/stats",
        text="Legendary 39",
        template="Legendary {legendary}",
        queries=(_sql("legendary", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 5"),),
        formats=(("legendary", "int"),),
        build=PIN,
        why="live /stats Item quality: Legendary (quality = 5)",
    ),
    Claim(
        id="stats/quality/artifact",
        page="/stats",
        text="Artifact 16",
        template="Artifact {artifact}",
        queries=(_sql("artifact", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 6"),),
        formats=(("artifact", "int"),),
        build=PIN,
        why="live /stats Item quality: Artifact (quality = 6)",
    ),
    Claim(
        id="stats/quality/heirloom",
        page="/stats",
        text="Heirloom 4",
        template="Heirloom {heirloom}",
        queries=(_sql("heirloom", "SELECT COUNT(*) AS n FROM r_items WHERE quality = 7"),),
        formats=(("heirloom", "int"),),
        build=PIN,
        why="live /stats Item quality: Heirloom (quality = 7)",
    ),
    # Item classes (13)
    Claim(
        id="stats/item-class/armor",
        page="/stats",
        text="Armor 15209",
        template="Armor {armor}",
        queries=(_sql("armor", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Armor'"),),
        formats=(("armor", "int"),),
        build=PIN,
        why="live /stats Item classes: Armor",
    ),
    Claim(
        id="stats/item-class/quest",
        page="/stats",
        text="Quest 4068",
        template="Quest {quest}",
        queries=(_sql("quest", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Quest'"),),
        formats=(("quest", "int"),),
        build=PIN,
        why="live /stats Item classes: Quest",
    ),
    Claim(
        id="stats/item-class/weapon",
        page="/stats",
        text="Weapon 3871",
        template="Weapon {weapon}",
        queries=(_sql("weapon", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Weapon'"),),
        formats=(("weapon", "int"),),
        build=PIN,
        why="live /stats Item classes: Weapon",
    ),
    Claim(
        id="stats/item-class/recipe",
        page="/stats",
        text="Recipe 2975",
        template="Recipe {recipe}",
        queries=(_sql("recipe", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Recipe'"),),
        formats=(("recipe", "int"),),
        build=PIN,
        why="live /stats Item classes: Recipe",
    ),
    Claim(
        id="stats/item-class/consumable",
        page="/stats",
        text="Consumable 2484",
        template="Consumable {consumable}",
        queries=(_sql("consumable", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Consumable'"),),
        formats=(("consumable", "int"),),
        build=PIN,
        why="live /stats Item classes: Consumable",
    ),
    Claim(
        id="stats/item-class/miscellaneous",
        page="/stats",
        text="Miscellaneous 2295",
        template="Miscellaneous {miscellaneous}",
        queries=(_sql("miscellaneous", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Miscellaneous'"),),
        formats=(("miscellaneous", "int"),),
        build=PIN,
        why="live /stats Item classes: Miscellaneous",
    ),
    Claim(
        id="stats/item-class/trade-goods",
        page="/stats",
        text="Trade Goods 664",
        template="Trade Goods {trade_goods}",
        queries=(_sql("trade_goods", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Trade Goods'"),),
        formats=(("trade_goods", "int"),),
        build=PIN,
        why="live /stats Item classes: Trade Goods",
    ),
    Claim(
        id="stats/item-class/container",
        page="/stats",
        text="Container 156",
        template="Container {container}",
        queries=(_sql("container", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Container'"),),
        formats=(("container", "int"),),
        build=PIN,
        why="live /stats Item classes: Container",
    ),
    Claim(
        id="stats/item-class/key",
        page="/stats",
        text="Key 150",
        template="Key {key_items}",
        queries=(_sql("key_items", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Key'"),),
        formats=(("key_items", "int"),),
        build=PIN,
        why="live /stats Item classes: Key",
    ),
    Claim(
        id="stats/item-class/reagent",
        page="/stats",
        text="Reagent 50",
        template="Reagent {reagent}",
        queries=(_sql("reagent", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Reagent'"),),
        formats=(("reagent", "int"),),
        build=PIN,
        why="live /stats Item classes: Reagent",
    ),
    Claim(
        id="stats/item-class/projectile",
        page="/stats",
        text="Projectile 46",
        template="Projectile {projectile}",
        queries=(_sql("projectile", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Projectile'"),),
        formats=(("projectile", "int"),),
        build=PIN,
        why="live /stats Item classes: Projectile",
    ),
    Claim(
        id="stats/item-class/quiver",
        page="/stats",
        text="Quiver 41",
        template="Quiver {quiver}",
        queries=(_sql("quiver", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'Quiver'"),),
        formats=(("quiver", "int"),),
        build=PIN,
        why="live /stats Item classes: Quiver",
    ),
    Claim(
        id="stats/item-class/wow-token",
        page="/stats",
        text="WoW Token 2",
        template="WoW Token {wow_token}",
        queries=(_sql("wow_token", "SELECT COUNT(*) AS n FROM r_items WHERE item_class = 'WoW Token'"),),
        formats=(("wow_token", "int"),),
        build=PIN,
        why="live /stats Item classes: WoW Token",
    ),
    # Coverage (3)
    Claim(
        id="stats/coverage/sell-price-recorded",
        page="/stats",
        text="Items with a recorded sell price 24511",
        template="Items with a recorded sell price {priced}",
        queries=(_sql("priced", "SELECT COUNT(sell_price_copper) AS n FROM r_items"),),
        formats=(("priced", "int"),),
        build=PIN,
        why="live /stats Coverage: items with a non-null sell_price_copper",
    ),
    Claim(
        id="stats/coverage/sell-price-unrecorded",
        page="/stats",
        text="Items with no recorded sell price 7500",
        template="Items with no recorded sell price {unpriced}",
        queries=(_sql("unpriced", "SELECT COUNT(*) - COUNT(sell_price_copper) AS n FROM r_items"),),
        formats=(("unpriced", "int"),),
        build=PIN,
        why="live /stats Coverage: items with NULL sell_price_copper",
    ),
    Claim(
        id="stats/coverage/starts-quest",
        page="/stats",
        text="Items that start a quest 556",
        template="Items that start a quest {starts_quest}",
        queries=(_sql("starts_quest", "SELECT COUNT(starts_quest) AS n FROM r_items"),),
        formats=(("starts_quest", "int"),),
        build=PIN,
        why="live /stats Coverage: items with a non-null starts_quest",
    ),
    # Sets by profession (4)
    Claim(
        id="stats/sets-by-profession/not-recorded",
        page="/stats",
        text="profession not recorded 541",
        template="profession not recorded {unrecorded}",
        queries=(_sql("unrecorded", "SELECT COUNT(*) AS n FROM r_sets WHERE profession IS NULL OR profession = ''"),),
        formats=(("unrecorded", "int"),),
        build=PIN,
        why="live /stats Sets by profession: unrecorded (profession IS NULL or empty)",
    ),
    Claim(
        id="stats/sets-by-profession/leatherworking",
        page="/stats",
        text="Leatherworking 2",
        template="Leatherworking {leatherworking}",
        queries=(_sql("leatherworking", "SELECT COUNT(*) AS n FROM r_sets WHERE profession = 'Leatherworking'"),),
        formats=(("leatherworking", "int"),),
        build=PIN,
        why="live /stats Sets by profession: Leatherworking",
    ),
    Claim(
        id="stats/sets-by-profession/blacksmithing",
        page="/stats",
        text="Blacksmithing 1",
        template="Blacksmithing {blacksmithing}",
        queries=(_sql("blacksmithing", "SELECT COUNT(*) AS n FROM r_sets WHERE profession = 'Blacksmithing'"),),
        formats=(("blacksmithing", "int"),),
        build=PIN,
        why="live /stats Sets by profession: Blacksmithing",
    ),
    Claim(
        id="stats/sets-by-profession/tailoring",
        page="/stats",
        text="Tailoring 1",
        template="Tailoring {tailoring}",
        queries=(_sql("tailoring", "SELECT COUNT(*) AS n FROM r_sets WHERE profession = 'Tailoring'"),),
        formats=(("tailoring", "int"),),
        build=PIN,
        why="live /stats Sets by profession: Tailoring",
    ),
)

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
    if kind == "int":
        if value is None:
            raise ValueError("no value to count")
        return str(int(value))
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


def check_live_stats(ctx):
    """Verify all 34 /stats claims against a live read model database.

    `/stats` reads only `r_*` tables from the read model (no client tables),
    so `read_model_meta.build` must equal `PIN`; if `client_build` is recorded
    it must also equal `PIN`. Section partition sums (quality, item_class,
    sell-price coverage, sets-by-profession) are cross-checked against table
    totals.
    """
    conn = sqlite3.connect(f"file:{ctx.read_db}?mode=ro", uri=True)
    try:
        claims = LIVE_STATS_CLAIMS
        findings = _table_findings(claims)
        build_val = _meta(conn, "build")
        if build_val != PIN:
            findings.append((
                "pin", "read_model_meta.build",
                f"is {build_val!r}; the /stats claim table pins {PIN!r}",
            ))
        client_build_val = _meta(conn, "client_build")
        if client_build_val and client_build_val != PIN:
            findings.append((
                "pin", "read_model_meta.client_build",
                f"is {client_build_val!r}; the /stats claim table pins {PIN!r}",
            ))
        for claim in claims:
            if claim.build != PIN:
                findings.append((
                    "pin", claim.id,
                    f"names build {claim.build!r}, the gate pins {PIN!r}",
                ))
        if findings:
            return findings
        status, _, body, _ = ctx.server.respond("/stats", {}, ctx.read_db, ctx.read_db)
        if status != 200:
            return [("claim", "/stats", f"the /stats page answered {status}, not 200")]
        bodies = {"/stats": body.decode("utf-8", "replace")}
        pages = {"/stats": page_text(body)}
        findings += check_claims(pages, claims, conn, ctx.module_dir)
        findings += check_sums(pages, bodies)
        findings += check_coverage(pages, claims, conn)
        # Partition sum invariants over the 34 recomputed /stats figures.
        totals = {
            c.id: int(conn.execute(c.queries[0][1]).fetchone()[0])
            for c in claims
        }
        items_total = totals["stats/records/items"]
        sets_total = totals["stats/records/sets"]
        quality_sum = sum(v for k, v in totals.items() if k.startswith("stats/quality/"))
        class_sum = sum(v for k, v in totals.items() if k.startswith("stats/item-class/"))
        prof_sum = sum(v for k, v in totals.items() if k.startswith("stats/sets-by-profession/"))
        priced_sum = (totals["stats/coverage/sell-price-recorded"]
                      + totals["stats/coverage/sell-price-unrecorded"])
        for label, part_sum, whole in (
            ("Item quality partition", quality_sum, items_total),
            ("Item classes partition", class_sum, items_total),
            ("Sell price coverage partition", priced_sum, items_total),
            ("Sets by profession partition", prof_sum, sets_total),
        ):
            if part_sum != whole:
                findings.append((
                    "sum", "/stats",
                    f"{label} sums to {part_sum}, expected {whole}",
                ))
        return findings
    finally:
        conn.close()


def claim_table_rows(ctx, claims=CLAIMS):
    """The verified table: id, page, the pinned text, the SQL, the build."""
    conn = sqlite3.connect(f"file:{ctx.read_db}?mode=ro", uri=True)
    rows = []
    try:
        for claim in claims:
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


def report(ctx, findings, as_json=False, claims=CLAIMS, scanned_pages=SCANNED_PAGES):
    if as_json:
        payload = {
            "ok": not findings,
            "build": PIN,
            "claims": claim_table_rows(ctx, claims) if not findings else [],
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
    rows = claim_table_rows(ctx, claims)
    width_id = max(len(row["id"]) for row in rows)
    for row in rows:
        print(f"{row['id']:<{width_id}}  {row['page']:<12}  {row['build']:<14}  "
              f"{row['text']}")
        print(f"{'':<{width_id}}  {'':<12}  {'SQL':<14}  {row['sql']}")
    for page, reason in OUT_OF_SCOPE.items():
        print(f"not scanned: {page} — {reason}")
    print(f"PASS numbers — {len(rows)} claim(s) over {len(scanned_pages)} seeded "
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

        # 5. A /stats count that moves by one: stats_document reports one more
        #    record than the table holds; the labeled /stats claim must go red.
        module_copy = tmp / "module-stats"
        shutil.copytree(Path(args.module_dir), module_copy)
        _plant(module_copy, "server.py",
               '        totals.append({"label": label, "facet": None, "kind": kind,\n'
               '                       "count": int(count)})',
               '        totals.append({"label": label, "facet": None, "kind": kind,\n'
               '                       "count": int(count) + (1 if kind == "items" else 0)})')
        child = argparse.Namespace(module_dir=module_copy, fixture=args.fixture,
                                   client_fixture=args.client_fixture, read_db=None)
        code, output = _run_child(child, "claim")
        expect_red("stats-count-moves-by-one canary", "claim", code, output,
                   "stats/records/items")

    if failures:
        print(f"FAIL self-test — {failures} canary(ies) did not go red for their reason")
        return 1
    print(f"PASS self-test: every planted defect failed its rule ({len(canaries)})")
    return 0


# ---------------------------------------------------------------- main

ANCHOR_READ_MODEL = str(DEFAULT_LIVE_READ_DB.relative_to(ROOT))
ANCHOR_CLIENT_SQLITE = (f"wow-sync/databases/polestar/data/sources/"
                        f"client-tables/{PIN}/client_items.sqlite3")
# Two databases, two natures, two instruments. The client-tables sqlite is a
# deterministic build from the pinned CSVs, so its bytes are evidence: same CSV
# bytes in, same sqlite bytes out. The read model is rebuilt by its own builder
# and the hotfix sweep writes its ledger into it between builds. The read model
# is pinned by canonical content: per table, every row in rowid order, every
# column. Only the volatile meta KEYS are dropped -- `read_model_meta`'s own
# `built_at`, `objectives_checked_at`, `hotfix_stale`. The `built_at` COLUMN on
# the `r_*` tables is data and is pinned like any other column (VA01): a build
# that stamps a new `built_at` on its rows is a deliberate change needing a
# reviewed re-pin, not a schedule to hide. A planted data change goes red.
ANCHOR_MODES = {ANCHOR_READ_MODEL: "content", ANCHOR_CLIENT_SQLITE: "sha256"}
ANCHOR_SCHEMA = "data-contract-anchors/3"
ANCHOR_VOLATILE_META_KEYS = ("built_at", "objectives_checked_at",
                             "hotfix_stale")
# Trigram FTS internals are the index's own layout, not the pages' data: the
# rows they index are pinned on the content tables above, and a rebuild under a
# different SQLite build may lay the blocks out differently. FTS tables are
# excluded by KIND (a `CREATE VIRTUAL TABLE ... USING fts5` and the shadow
# tables it owns), never by name suffix (VA05). Membership is still checked --
# every `_fts_docsize` must cover its row table -- so a truncated index is red.
ANCHOR_FTS_SHADOW_SUFFIXES = ("_config", "_data", "_docsize", "_idx", "_content")


def _digest_rows(rows):
    import hashlib
    digest = hashlib.sha256()
    for row in rows:
        digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
        digest.update(b"\x1f")
    return digest.hexdigest()


def _table_columns(con, table):
    return [row[1] for row in con.execute(f'PRAGMA table_info("{table}")')]


def _column_digests(con, table, columns):
    """sha256 per column over that column's values in rowid order.

    Column digests are a reporting aid, not an independence guarantee: when the
    whole-table digest moves under an unchanged row count they name WHICH column
    moved. The whole-table digest is the check, and the verifier re-derives that
    through its own independent path (`_verify_table_content`).
    """
    import hashlib
    result = {}
    for name in columns:
        digest = hashlib.sha256()
        try:
            rows = con.execute(
                f'SELECT "{name}" FROM "{table}" ORDER BY rowid').fetchall()
        except sqlite3.Error:
            rows = con.execute(f'SELECT "{name}" FROM "{table}"').fetchall()
        for (value,) in rows:
            digest.update(repr(value).encode("utf-8", "surrogatepass"))
            digest.update(b"\x1f")
        result[name] = digest.hexdigest()
    return result


def _table_content(con, table):
    """Rows of one table in rowid order, every column pinned.

    No column is dropped by name: `built_at` here is data, not a build stamp
    (VA01). The only volatile drop is `read_model_meta`'s own keys, handled by
    the caller, not here.
    """
    columns = _table_columns(con, table)
    select = ", ".join(f'"{name}"' for name in columns) if columns else "rowid"
    try:
        rows = con.execute(
            f'SELECT {select} FROM "{table}" ORDER BY rowid').fetchall()
    except sqlite3.Error:
        # A WITHOUT ROWID table has no insert order to preserve; a sorted
        # digest is still deterministic and still moves when a row moves.
        rows = sorted(
            con.execute(f'SELECT {select} FROM "{table}"').fetchall(),
            key=repr)
    return {"rows": len(rows), "sha256": _digest_rows(rows),
            "columns": _column_digests(con, table, columns)}


class _UnreadableDatabase(Exception):
    """A data file could not be opened or queried as sqlite: unverifiable."""


def _open_readonly(path):
    """Open a sqlite read-only; turn an unreadable/corrupt file into a named
    `_UnreadableDatabase` so a caller never emits a raw traceback (VA06)."""
    try:
        return sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True)
    except (sqlite3.Error, OSError) as exc:
        raise _UnreadableDatabase(f"{Path(path)} unreadable: {exc}") from exc


def _table_classes(con):
    """(content_names, fts_names) for one sqlite, split by KIND not name (VA05).

    A plain table whose name merely ends in `_fts` is content and gets pinned. A
    real `CREATE VIRTUAL TABLE ... USING fts5` and the shadow tables it owns
    (`*_config`, `*_data`, `*_idx`, `*_docsize`, `*_content`) are the index's
    own layout and are skipped.
    """
    rows = con.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table' "
        "ORDER BY name").fetchall()
    fts = set()
    for name, sql in rows:
        if (sql and re.match(r"\s*CREATE\s+VIRTUAL\s+TABLE\b", sql, re.I)
                and re.search(r"\bUSING\s+fts[345]\b", sql, re.I)):
            fts.add(name)
    for name, _sql in rows:
        if name in fts:
            continue
        for suffix in ANCHOR_FTS_SHADOW_SUFFIXES:
            if name.endswith(suffix) and name[:-len(suffix)] in fts:
                fts.add(name)
                break
    content = [name for name, _sql in rows if name not in fts]
    return content, fts


def _meta_content(con):
    """read_model_meta's `{rows, sha256}` over the non-volatile keys."""
    marks = ",".join("?" * len(ANCHOR_VOLATILE_META_KEYS))
    rows = con.execute(
        "SELECT key, value FROM read_model_meta "
        f"WHERE key NOT IN ({marks}) ORDER BY key",
        ANCHOR_VOLATILE_META_KEYS).fetchall()
    return {"rows": len(rows), "sha256": _digest_rows(rows)}


def read_model_content(path):
    """({table: {rows, sha256, columns}}, index gaps) over the reproducible slice.

    Raises `_UnreadableDatabase` when the file is not a readable sqlite, so a
    caller can turn it into a named UNVERIFIED refusal instead of a traceback
    (VA06).
    """
    con = _open_readonly(path)
    try:
        names, content_names, _fts = _table_names(con)
        content = {}
        for name in content_names:
            if name == "read_model_meta":
                content[name] = _meta_content(con)
                continue
            content[name] = _table_content(con, name)
        return content, _fts_gaps(con, names)
    except sqlite3.Error as exc:
        raise _UnreadableDatabase(f"{Path(path)} unreadable: {exc}") from exc
    finally:
        con.close()


def _table_names(con):
    """(all_table_names, content_names, fts_names) in one sqlite_master read."""
    all_names = [row[0] for row in con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    content_names, fts = _table_classes(con)
    return all_names, content_names, fts


def _fts_gaps(con, names):
    """Membership gaps: every `_fts_docsize` must cover its row table."""
    gaps = []
    for name in names:
        if not name.endswith("_fts_docsize"):
            continue
        source = "r_" + name[:-len("_fts_docsize")]
        if source not in names:
            continue
        indexed = con.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
        rows = con.execute(f'SELECT count(*) FROM "{source}"').fetchone()[0]
        if indexed != rows:
            gaps.append(
                f"index {name} covers {indexed} of {rows} {source} rows")
    return gaps


def _verify_table_content(con, table):
    """Independent re-derivation of one table's pinned digest (VA02).

    Deliberately a second implementation of the content digest: its own column
    walk, its own cursor iteration and its own hashlib loop, sharing no code
    object with `_table_content`/`_digest_rows`. Both agree on identical data,
    so a clean tree verifies; a bug planted in the recorder's walk affects only
    the recorder, so --verify-anchor names the real bytes and a blob the buggy
    recorder wrote goes red. Unifying the two would delete the check: the point
    of --verify-anchor is that the pins describe the bytes, not that the blob
    equals whatever the current code computes twice.
    """
    import hashlib
    columns = [row[1] for row in con.execute(f'PRAGMA table_info("{table}")')]
    select = ", ".join(f'"{name}"' for name in columns) if columns else "rowid"
    digest = hashlib.sha256()
    count = 0
    try:
        cursor = con.execute(f'SELECT {select} FROM "{table}" ORDER BY rowid')
        for row in cursor:
            digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
            digest.update(b"\x1f")
            count += 1
    except sqlite3.Error:
        rows = sorted(
            con.execute(f'SELECT {select} FROM "{table}"').fetchall(), key=repr)
        digest = hashlib.sha256()
        for row in rows:
            digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
            digest.update(b"\x1f")
        count = len(rows)
    return {"rows": count, "sha256": digest.hexdigest(),
            "columns": _column_digests(con, table, columns)}


def _verify_meta_content(con):
    """Independent mirror of `_meta_content` for --verify-anchor (VA02)."""
    import hashlib
    marks = ",".join("?" * len(ANCHOR_VOLATILE_META_KEYS))
    rows = con.execute(
        "SELECT key, value FROM read_model_meta "
        f"WHERE key NOT IN ({marks}) ORDER BY key",
        ANCHOR_VOLATILE_META_KEYS).fetchall()
    digest = hashlib.sha256()
    for row in rows:
        digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
        digest.update(b"\x1f")
    return {"rows": len(rows), "sha256": digest.hexdigest()}


def _verify_read_model_content(path):
    """Independent content map for --verify-anchor: {table: {rows, sha256, columns}}.

    Mirrors `read_model_content`'s table walk and exclusions, but digests every
    content table through `_verify_table_content` -- the independent pass -- so
    a derivation bug in `_table_content` cannot confirm itself against a blob
    its own recorder wrote (VA02). Raises `_UnreadableDatabase` (VA06).
    """
    con = _open_readonly(path)
    try:
        _names, content_names, _fts = _table_names(con)
        content = {}
        for name in content_names:
            if name == "read_model_meta":
                content[name] = _verify_meta_content(con)
                continue
            content[name] = _verify_table_content(con, name)
        return content
    except sqlite3.Error as exc:
        raise _UnreadableDatabase(f"{Path(path)} unreadable: {exc}") from exc
    finally:
        con.close()


def _changed_columns(actual, expected):
    """Columns whose committed digest differs, for a table that moved."""
    expected_columns = expected.get("columns") if isinstance(expected, dict) else {}
    if not expected_columns:
        return []
    actual_columns = actual.get("columns") if isinstance(actual, dict) else {}
    return sorted(
        name for name in expected_columns
        if actual_columns.get(name) != expected_columns.get(name))


def _anchor_delta(previous, document):
    """Table-level lines describing what a re-record changed; empty if none."""
    lines = []
    try:
        before = json.loads(previous).get("files", {})
    except (TypeError, ValueError):
        return lines
    for relative, pin in document["files"].items():
        old = before.get(relative) or {}
        if isinstance(old, str):
            # The first pin document carried a bare sha256 string per file.
            old = {"mode": "sha256", "sha256": old}
        if pin.get("mode") != old.get("mode"):
            lines.append(f"{relative}: mode {old.get('mode')!r} -> "
                         f"{pin.get('mode')!r}")
            continue
        if pin.get("mode") == "sha256":
            if old.get("sha256") != pin.get("sha256"):
                lines.append(f"{relative}: sha256 "
                             f"{str(old.get('sha256'))[:12]}... -> "
                             f"{pin['sha256'][:12]}...")
            continue
        old_tables = old.get("tables") if isinstance(old, dict) else {}
        new_tables = pin.get("tables") if isinstance(pin, dict) else {}
        old_tables = old_tables if isinstance(old_tables, dict) else {}
        new_tables = new_tables if isinstance(new_tables, dict) else {}
        for table in sorted(set(old_tables) | set(new_tables)):
            before_entry = old_tables.get(table)
            after_entry = new_tables.get(table)
            before_entry = before_entry if isinstance(before_entry, dict) else {}
            after_entry = after_entry if isinstance(after_entry, dict) else {}
            if table not in new_tables:
                lines.append(f"{relative}: table {table} dropped")
            elif table not in old_tables:
                lines.append(f"{relative}: table {table} added "
                             f"({after_entry.get('rows')} rows)")
            elif before_entry.get("sha256") != after_entry.get("sha256"):
                lines.append(
                    f"{relative}: table {table} "
                    f"{before_entry.get('rows')} -> "
                    f"{after_entry.get('rows')} rows, "
                    f"{str(before_entry.get('sha256'))[:12]}... -> "
                    f"{str(after_entry.get('sha256'))[:12]}...")
    return lines


def derive_anchor_document(home):
    """The pin document the data tree at `home` derives to.

    One derivation, two consumers: --record-anchor writes it as a reviewed
    commit, and --verify-anchor re-derives through this same function and
    compares with the committed blob. The table walk, the volatile-key drop
    list and the ordering rule live here and nowhere else; docs/qa/PREFLIGHT.md
    names a second implementation of the rule as the bug this repository keeps
    catching. Refusals come back as (kind, message) pairs, each message
    already naming its target, so every caller prefixes its own mode name.
    """
    import hashlib
    files = {}
    refusals = []
    for relative, mode in ANCHOR_MODES.items():
        path = Path(home) / relative
        if not path.is_file():
            refusals.append(("UNVERIFIED", f"missing {path}"))
            return None, refusals
        if mode == "sha256":
            try:
                with path.open("rb") as handle:
                    files[relative] = {
                        "mode": "sha256",
                        "sha256": hashlib.file_digest(handle, "sha256").hexdigest(),
                    }
            except OSError as exc:
                refusals.append(("UNVERIFIED", f"unreadable {path}: {exc}"))
                return None, refusals
            continue
        try:
            content, gaps = read_model_content(path)
        except _UnreadableDatabase as exc:
            refusals.append(("UNVERIFIED", str(exc)))
            return None, refusals
        if gaps:
            refusals.extend(("FAIL", f"{relative} {gap}") for gap in gaps)
            return None, refusals
        files[relative] = {
            "mode": "content",
            "exclude": {
                "meta_keys": list(ANCHOR_VOLATILE_META_KEYS),
            },
            "tables": content,
        }
    document = {
        "schema": ANCHOR_SCHEMA,
        "build": PIN,
        "recipe": "python3 testing/numbers_gate.py --provenance-anchor",
        "files": files,
    }
    return document, []


def _anchor_text(document):
    """The one serialization both the recorder and the verifier produce."""
    return json.dumps(document, indent=2) + "\n"


def record_anchor(home, anchor):
    """Write the pin document from the data tree. A record is a reviewed commit.

    Recording reads the sqlite files the pages read and writes their digests. It
    verifies nothing about where those bytes came from: the review of the diff is
    what says the new bytes are the ones the sources justify, per
    docs/data-contract.md ("a deliberate rebuild needs review of new bytes and
    new pins in one commit"). --verify-anchor closes that loop: it re-derives
    through the same function and compares with the blob committed at HEAD.
    """
    anchor = Path(anchor)
    document, refusals = derive_anchor_document(home)
    if document is None:
        for kind, message in refusals:
            print(f"{kind} record-anchor: {message}")
        return 3 if all(kind == "UNVERIFIED" for kind, _ in refusals) else 1
    text = _anchor_text(document)
    previous = anchor.read_text(encoding="utf-8") if anchor.is_file() else ""
    if text == previous:
        print(f"record-anchor: unchanged {anchor}")
        return 0
    delta = _anchor_delta(previous, document)
    anchor.write_text(text, encoding="utf-8")
    print(f"record-anchor: wrote {anchor}")
    for line in delta:
        print(f"  {line}")
    return 0


def provenance_anchor(home, anchor):
    """Independent committed pins, never a digest read from the sqlite itself."""
    import hashlib
    anchor = Path(anchor)
    try:
        document = json.loads(anchor.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"UNVERIFIED provenance-anchor: anchor unreadable: {exc}")
        return 3
    files = document.get("files") or {}
    if not files:
        print("FAIL provenance-anchor: empty file inventory")
        return 1
    # The default anchor must name both required databases; --anchor is an
    # explicit mutation-test override, never used by the registered lane.
    if anchor == ROOT / "testing/fixtures/data-contract/anchors.json":
        if document.get("build") != PIN \
                or set(files) != set(ANCHOR_MODES):
            print("FAIL provenance-anchor: build or required sqlite "
                  "inventory changed")
            return 1
    failures = []
    unverified = []
    for relative, pin in files.items():
        path = Path(home) / relative
        if not path.is_file():
            unverified.append(f"UNVERIFIED provenance-anchor: missing {path}")
            continue
        mode = pin.get("mode") if isinstance(pin, dict) else "sha256"
        if mode == "sha256":
            with path.open("rb") as handle:
                actual = hashlib.file_digest(handle, "sha256").hexdigest()
            expected = str(pin.get("sha256") or "")
            if actual != expected:
                failures.append(
                    f"FAIL provenance-anchor: {relative} expected {expected} "
                    f"found {actual}")
            else:
                print(f"PASS provenance-anchor: {relative} sha256 {actual}")
            continue
        if mode != "content":
            failures.append(
                f"FAIL provenance-anchor: {relative} names unknown mode "
                f"{mode!r}")
            continue
        try:
            content, gaps = read_model_content(path)
        except _UnreadableDatabase as exc:
            unverified.append(f"UNVERIFIED provenance-anchor: {exc}")
            continue
        failures.extend(
            f"FAIL provenance-anchor: {relative} {gap}" for gap in gaps)
        pinned = pin.get("tables") or {}
        for table in sorted(pinned):
            actual = content.get(table)
            expected = pinned[table] or {}
            if actual is None:
                failures.append(
                    f"FAIL provenance-anchor: {relative} lost pinned table "
                    f"{table}")
            elif (actual["sha256"] != expected.get("sha256")
                  or actual["rows"] != expected.get("rows")):
                failures.append(
                    f"FAIL provenance-anchor: {relative} table {table} "
                    f"content moved: expected {expected.get('rows')} rows "
                    f"{str(expected.get('sha256'))[:12]}... found "
                    f"{actual['rows']} rows {actual['sha256'][:12]}...")
            else:
                print(f"PASS provenance-anchor: {relative} {table} "
                      f"{actual['rows']} rows {actual['sha256'][:12]}...")
        for table in sorted(content):
            if table not in pinned:
                failures.append(
                    f"FAIL provenance-anchor: {relative} gained unpinned "
                    f"table {table}")
    for line in unverified + failures:
        print(line)
    return 1 if failures else 3 if unverified else 0


def _raw_sha256(path):
    """The independent recomputation: raw hashlib, chunk by chunk, over the file.

    This is deliberately a second implementation -- manual digest updates
    instead of hashlib.file_digest inside the derivation, and no code path
    shared with the recorder -- because it answers a different question: not
    "what does the recorder compute" but "is the committed pin the hash of this
    file?", computed without repo arithmetic (docs/data-contract.md promise 2;
    case 3: the normal CSV self-digest cannot satisfy this check). Deleting it
    as duplication would delete the check. Card t_d775002d.
    """
    import hashlib
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(1 << 20)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _committed_anchor_text(anchor, repo_root):
    """The blob committed at HEAD for `anchor`, read with `git show`.

    The working file is never the source: a tampered checkout must not be able
    to agree with a tampered pin. Returns (text, None), or (None, reason).
    """
    try:
        relative = Path(anchor).resolve().relative_to(Path(repo_root).resolve())
    except (ValueError, OSError):
        return None, (f"anchor {anchor} is not inside repository {repo_root}; "
                      f"verification reads committed blobs only")
    command = ["git", "-C", str(repo_root), "show",
               f"HEAD:{relative.as_posix()}"]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        detail = (done.stderr or "").strip().splitlines()
        return None, (f"`{' '.join(command)}` failed: "
                      f"{detail[0] if detail else 'no blob at HEAD'}")
    return done.stdout, None


def verify_anchor(home, anchor, repo_root=None, committed_text=None):
    """Prove the committed pins are derived from this data, not typed.

    --provenance-anchor verifies data against pins; this is the mirror. It
    re-derives the content pins through the INDEPENDENT pass
    (`_verify_read_model_content` -> `_verify_table_content`), never the
    recorder's `derive_anchor_document`, and compares each table against the
    blob committed at HEAD -- read with `git show`, never the working file. The
    sha256-mode pin is recomputed with the independent raw-hashlib pass
    `_raw_sha256`. Exit codes follow the contract: 0 derived and identical,
    1 a named mismatch, 3 the data or the committed blob is absent (UNVERIFIED,
    never PASS). The PASS line names the home and the read-model file it read
    (VA04).

    What it cannot cover: whether the builder's science is sound (a pin is not
    proof beyond these two files), and any database outside ANCHOR_MODES.
    `repo_root` and `committed_text` are injection points for
    --anchor-self-test, never production overrides.
    """
    repo_root = Path(repo_root) if repo_root is not None else ROOT
    anchor = Path(anchor)
    home = Path(home).resolve()
    failures = []
    unverified = []
    content_tables = []

    if committed_text is None:
        committed_text, reason = _committed_anchor_text(anchor, repo_root)
        if committed_text is None:
            print(f"UNVERIFIED verify-anchor: {reason}")
            return 3
    try:
        committed = json.loads(committed_text)
    except ValueError as exc:
        print(f"FAIL verify-anchor: the committed blob is not JSON: {exc}")
        return 1
    pinned_files = committed.get("files") or {}
    if (committed.get("schema") != ANCHOR_SCHEMA
            or committed.get("build") != PIN
            or set(pinned_files) != set(ANCHOR_MODES)):
        print("FAIL verify-anchor: the committed blob shape drifted "
              f"(schema={committed.get('schema')!r}, "
              f"build={committed.get('build')!r}, "
              f"files={sorted(pinned_files)})")
        return 1

    # The independent recomputation runs ahead of everything that shares code
    # with the recorder: raw hashlib over the file bytes vs the committed pin.
    for relative, mode in ANCHOR_MODES.items():
        if mode != "sha256":
            continue
        path = Path(home) / relative
        if not path.is_file():
            unverified.append(f"UNVERIFIED verify-anchor: missing {path}")
            continue
        expected = str((pinned_files.get(relative) or {}).get("sha256") or "")
        actual = _raw_sha256(path)
        if actual != expected:
            failures.append(
                f"FAIL verify-anchor: {relative} sha256 recomputed from the "
                f"file bytes does not match the committed pin: expected "
                f"{expected} found {actual}")
        else:
            print(f"PASS verify-anchor: {relative} sha256 {actual} recomputed "
                  f"independently of the derivation")

    # Content mode: an INDEPENDENT per-table re-derivation (VA02), never the
    # recorder's derive_anchor_document, so a derivation bug paying the
    # recorder cannot confirm itself against a blob its own recorder wrote.
    for relative, mode in ANCHOR_MODES.items():
        if mode != "content":
            continue
        path = Path(home) / relative
        if not path.is_file():
            unverified.append(f"UNVERIFIED verify-anchor: missing {path}")
            continue
        try:
            derived = _verify_read_model_content(path)
        except _UnreadableDatabase as exc:
            unverified.append(f"UNVERIFIED verify-anchor: {exc}")
            continue
        pinned = (pinned_files.get(relative) or {}).get("tables") or {}
        for table in sorted(derived):
            if table not in pinned:
                failures.append(
                    f"FAIL verify-anchor: {relative} gained table {table} "
                    f"({derived[table]['rows']} rows) not in the committed pin")
        for table in sorted(pinned):
            expected = pinned[table] or {}
            if table not in derived:
                failures.append(
                    f"FAIL verify-anchor: {relative} lost pinned table {table}")
                continue
            actual = derived[table]
            if (actual["sha256"] != expected.get("sha256")
                    or actual["rows"] != expected.get("rows")):
                changed = _changed_columns(actual, expected)
                column_note = (f"; changed column(s): {', '.join(changed)}"
                               if changed else "")
                failures.append(
                    f"FAIL verify-anchor: {relative} table {table} content "
                    f"moved: expected {expected.get('rows')} rows "
                    f"{str(expected.get('sha256'))[:12]}... found "
                    f"{actual['rows']} rows {actual['sha256'][:12]}..."
                    f"{column_note}")
            else:
                content_tables.append(table)
                print(f"PASS verify-anchor: {relative} {table} "
                      f"{actual['rows']} rows {actual['sha256'][:12]}...")

    for line in unverified + failures:
        print(line)

    if not failures and not unverified:
        print(f"PASS verify-anchor: re-derived byte-identical to the blob "
              f"committed at HEAD; home {home}, "
              f"read model {Path(home) / ANCHOR_READ_MODEL}, "
              f"client sqlite {Path(home) / ANCHOR_CLIENT_SQLITE}; "
              f"{len(pinned_files)} files, {len(content_tables)} pinned "
              f"tables: {', '.join(sorted(content_tables))}")
    return 1 if failures else 3 if unverified else 0


def anchor_self_test(args):
    """The canary for --verify-anchor: every plant must go red by name.

    Controls on a composed tree inside one TemporaryDirectory that restores
    itself: a clean recorded tree verifies through the real `git show` loader;
    one planted r_zones row under an untouched pin goes red naming the table;
    a hand-edited (typed) sha256 in the committed blob goes red naming its
    table; the client sqlite's bytes move while the digest it records for its
    own CSV source does not, and the independent raw-hash pass goes red naming
    the file; a missing database is UNVERIFIED exit 3; and a blob git cannot
    resolve is UNVERIFIED, never PASS. Nothing here touches the committed
    anchors.json or the live data tree. CONTRIBUTING.md: a gate without a
    canary is decoration.
    """
    global _table_content
    fixture_read = Path(args.fixture) / "read.db"
    if not fixture_read.is_file():
        print(f"FAIL anchor-self-test: no fixture read model at {fixture_read}")
        return 1
    with tempfile.TemporaryDirectory(prefix="anchor-selftest-") as temporary:
        temp = Path(temporary)
        home = temp / "home"
        read_model = home / ANCHOR_READ_MODEL
        read_model.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fixture_read, read_model)
        client = home / ANCHOR_CLIENT_SQLITE
        client.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(client) as conn:
            conn.executescript(
                "CREATE TABLE meta(sha256 TEXT); "
                "INSERT INTO meta VALUES('unchanged CSV digest'); "
                "CREATE TABLE items(value INTEGER); "
                "INSERT INTO items VALUES(1)")
        repo = temp / "repo"
        repo.mkdir()
        committed = repo / "anchors.json"

        def git(*cmd):
            done = subprocess.run(["git", "-C", str(repo), *cmd],
                                  capture_output=True, text=True)
            if done.returncode != 0:
                raise RuntimeError(
                    f"git {' '.join(cmd)}: {(done.stderr or '').strip()}")
            return done.stdout

        git("init", "-q")
        if record_anchor(home, committed):
            print("FAIL anchor-self-test: recording the composed tree refused")
            return 1
        git("add", "anchors.json")
        git("-c", "user.name=anchor-self-test",
            "-c", "user.email=anchor-self-test@invalid",
            "commit", "-qm", "recorded pins")
        pristine_read = temp / "read-model.pristine"
        pristine_client = temp / "client.pristine"
        pristine_committed = temp / "anchors.pristine.json"
        shutil.copyfile(read_model, pristine_read)
        shutil.copyfile(client, pristine_client)
        shutil.copyfile(committed, pristine_committed)

        def run_verify():
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                rc = verify_anchor(home, committed, repo_root=repo)
            return rc, buffer.getvalue()

        def expect_red(label, rc, output, needles):
            if rc != 1 or not all(needle in output for needle in needles):
                print(f"FAIL anchor-self-test: {label} escaped (rc={rc}); "
                      f"output:\\n{output.strip()}")
                return False
            print(f"PASS verify-anchor: {label}")
            return True

        # Control 1: the clean recorded tree verifies through the real loader,
        # and the PASS line names the home and the read model it read (VA04).
        rc, output = run_verify()
        if rc != 0:
            print(f"FAIL anchor-self-test: the clean tree did not verify "
                  f"(rc={rc}); output:\n{output.strip()}")
            return 1
        if str(read_model) not in output:
            print(f"FAIL anchor-self-test: the PASS line does not name the "
                  f"read model it read (VA04); output:\n{output.strip()}")
            return 1
        print("PASS verify-anchor: clean recorded tree re-derived "
              "byte-identical to the committed blob via git show, naming the "
              "read model")

        # Control 2: one planted r_zones row under an untouched pin.
        with sqlite3.connect(read_model) as conn:
            conn.execute("UPDATE r_zones SET name = name || ' (planted)' "
                         "WHERE area_id = (SELECT min(area_id) FROM r_zones)")
        rc, output = run_verify()
        if not expect_red("a planted r_zones row went red naming r_zones",
                          rc, output, ("r_zones", "FAIL verify-anchor")):
            return 1
        shutil.copyfile(pristine_read, read_model)

        # Control 3: a typed pin -- one hex digit of a committed table digest
        # edited by hand -- goes red naming its table. This is the direct
        # answer to "were the pins derived or typed".
        document = json.loads(pristine_committed.read_text(encoding="utf-8"))
        entry = document["files"][ANCHOR_READ_MODEL]["tables"]["r_items"]
        old = entry["sha256"]
        entry["sha256"] = ("0" if old[0] != "0" else "1") + old[1:]
        typed_text = json.dumps(document, indent=2) + "\n"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            rc = verify_anchor(home, committed, repo_root=repo,
                               committed_text=typed_text)
        if not expect_red("a hand-edited sha256 went red naming r_items",
                          rc, buffer.getvalue(), ("r_items", "FAIL verify-anchor")):
            return 1

        # Control 4: the client sqlite's bytes move while the digest it records
        # for its own CSV source does not; the independent pass must catch it.
        with sqlite3.connect(client) as conn:
            conn.execute("UPDATE items SET value = 2")
            untouched = conn.execute("SELECT sha256 FROM meta").fetchone()[0]
        if untouched != "unchanged CSV digest":
            print("FAIL anchor-self-test: the planted client change also moved "
                  "the CSV digest")
            return 1
        rc, output = run_verify()
        if not expect_red("the planted client sqlite went red naming the file "
                          "with its CSV digest unchanged",
                          rc, output, (ANCHOR_CLIENT_SQLITE, "FAIL verify-anchor")):
            return 1
        shutil.copyfile(pristine_client, client)

        # VA01: a `built_at` data column rewritten to per-row values goes red
        # naming the table AND the column -- `built_at` is pinned data, not a
        # build stamp dropped by name.
        with sqlite3.connect(read_model) as conn:
            conn.execute("UPDATE r_items SET built_at = 'semantic-' || id")
        rc, output = run_verify()
        if not expect_red("r_items.built_at rewritten went red naming the "
                          "table and column",
                          rc, output,
                          ("r_items", "built_at", "FAIL verify-anchor")):
            return 1
        shutil.copyfile(pristine_read, read_model)

        # VA05: a plain table whose name merely ends in `_fts` is content, not
        # an FTS shadow -- it is reported, never silently skipped.
        with sqlite3.connect(read_model) as conn:
            conn.execute("CREATE TABLE r_price_fts(sku TEXT, price INTEGER)")
            conn.execute("INSERT INTO r_price_fts VALUES('a', 1),('b', 2)")
        rc, output = run_verify()
        if not expect_red("a plain r_price_fts table was reported, not "
                          "silently skipped",
                          rc, output, ("r_price_fts", "FAIL verify-anchor")):
            return 1
        shutil.copyfile(pristine_read, read_model)

        # VA02: a bug planted in the recorder's derivation cannot confirm itself
        # against a blob its own recorder wrote -- the independent pass reads
        # the real bytes and the hand-recorded blob goes red naming r_zones.
        original_table_content = _table_content
        def _buggy_table_content(con, table):
            if table == "r_zones":
                return {"rows": 0, "sha256": "0" * 64, "columns": {}}
            return original_table_content(con, table)
        _table_content = _buggy_table_content
        try:
            buggy_doc, _ = derive_anchor_document(home)
        finally:
            _table_content = original_table_content
        buggy_text = _anchor_text(buggy_doc)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            rc = verify_anchor(home, committed, repo_root=repo,
                               committed_text=buggy_text)
        if not expect_red("a buggy recorder's blob went red through the "
                          "independent re-derivation naming r_zones",
                          rc, buffer.getvalue(),
                          ("r_zones", "FAIL verify-anchor")):
            return 1

        # VA06: garbage bytes at the read model are a named UNVERIFIED exit 3,
        # never a traceback.
        read_model.write_bytes(b"not a sqlite file" * 1000)
        rc, output = run_verify()
        if rc != 3 or "UNVERIFIED" not in output or "unreadable" not in output:
            print(f"FAIL anchor-self-test: a garbage read model was not a "
                  f"named UNVERIFIED exit (rc={rc}); output:\n{output.strip()}")
            return 1
        print("PASS verify-anchor: a garbage read model exits 3 UNVERIFIED, "
              "naming it unreadable")
        shutil.copyfile(pristine_read, read_model)

        # Control 5: a missing database is UNVERIFIED, never PASS.
        read_model.unlink()
        rc, output = run_verify()
        if rc != 3 or "UNVERIFIED" not in output or str(read_model) not in output:
            print(f"FAIL anchor-self-test: a missing sqlite was not an "
                  f"UNVERIFIED exit (rc={rc}); output:\\n{output.strip()}")
            return 1
        print("PASS verify-anchor: a missing sqlite exits 3, not PASS")
        shutil.copyfile(pristine_read, read_model)

        # Control 6: a blob git cannot resolve is UNVERIFIED, never PASS.
        empty = temp / "repo-empty"
        empty.mkdir()
        subprocess.run(["git", "-C", str(empty), "init", "-q"], check=True)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            rc = verify_anchor(home, empty / "anchors.json", repo_root=empty)
        if rc != 3 or "UNVERIFIED" not in buffer.getvalue():
            print(f"FAIL anchor-self-test: an unresolvable committed blob was "
                  f"not UNVERIFIED (rc={rc})")
            return 1
        print("PASS verify-anchor: a blob git cannot resolve exits 3")

    print("PASS anchor-self-test: clean green naming home and read model; "
          "planted r_zones row, r_items.built_at column, plain r_price_fts "
          "table, a buggy recorder's blob, typed pin, client sqlite bytes, "
          "garbage read db, missing db and unresolvable blob each named red")
    return 0


def contract_self_test(args):
    """A fixture stays green while an independently opened live copy moves +1.

    The anchor half plants the cases a byte-pinned draft cannot survive: a
    hotfix-sweep meta rewrite stays green with the pins untouched, a data row
    moved under an unchanged pin goes red, and the client sqlite's bytes move
    while its own recorded CSV digest does not.
    """
    clean = load_context(args)
    with tempfile.TemporaryDirectory(prefix="contract-numbers-") as temporary:
        temp = Path(temporary)
        live = temp / "wow_read.db"
        shutil.copyfile(clean.read_db, live)
        claims = tuple(c for c in CLAIMS if c.id.startswith("stats/"))
        global LIVE_STATS_CLAIMS
        original = LIVE_STATS_CLAIMS
        LIVE_STATS_CLAIMS = claims
        try:
            clean.read_db = live
            green = check_live_stats(clean)
            if green:
                print(f"FAIL live self-test clean: {green}")
                return 1
            print(f"PASS live-reproducibility clean: {len(claims)} stats claims")
            with sqlite3.connect(live) as conn:
                conn.execute("INSERT INTO r_items(id,name,item_class,quality) "
                             "VALUES(999998,'live delta','Armor',3)")
            red = check_live_stats(clean)
            if not any(where == "stats/records/items" for _, where, _ in red):
                print(f"FAIL live self-test: moved claim escaped: {red}")
                return 1
            for rule, where, detail in red:
                print(f"FAIL {rule} (expected planted red): {where}: {detail}")
            clean.read_db = Path(args.fixture) / "read.db"
            if check_live_stats(clean):
                print("FAIL unchanged fixture moved")
                return 1
            print("PASS live-reproducibility: unchanged fixture still agrees")
        finally:
            LIVE_STATS_CLAIMS = original

        # --- the anchor half, on a composed data tree -----------------------
        read_model = temp / ANCHOR_READ_MODEL
        read_model.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(args.fixture) / "read.db", read_model)
        client = temp / ANCHOR_CLIENT_SQLITE
        client.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(client) as conn:
            conn.executescript(
                "CREATE TABLE meta(sha256 TEXT); "
                "INSERT INTO meta VALUES('unchanged CSV digest'); "
                "CREATE TABLE items(value INTEGER); "
                "INSERT INTO items VALUES(1)")
        anchors = temp / "anchors.json"
        if record_anchor(temp, anchors):
            print("FAIL contract-numbers self-test: recording a composed tree "
                  "refused")
            return 1
        if provenance_anchor(temp, anchors):
            print("FAIL contract-numbers self-test: recorded tree did not "
                  "verify against its own pins")
            return 1
        pristine_read = temp / "read-model.pristine"
        pristine_client = temp / "client.pristine"
        shutil.copyfile(read_model, pristine_read)
        shutil.copyfile(client, pristine_client)

        # Control 1: a routine hotfix sweep rewrites the volatile meta keys
        # (`read_model_meta.built_at`, `hotfix_stale`) and stays green -- meta
        # volatility never touches the pins. The built_at COLUMN on r_* tables
        # is pinned data now (VA01): a rebuild that restamps rows is a
        # deliberate change needing a re-pin, not a green schedule.
        with sqlite3.connect(read_model) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO read_model_meta VALUES "
                "('built_at','2026-12-12T00:00:01Z')")
            conn.execute(
                "INSERT OR REPLACE INTO read_model_meta VALUES "
                "('hotfix_stale','{\"tables\": {}}')")
        routine = provenance_anchor(temp, anchors)
        if routine:
            print("FAIL contract-numbers self-test: a hotfix-sweep meta write "
                  "went red under unchanged pins")
            return 1
        print("PASS provenance-anchor: hotfix-sweep meta keys (new built_at "
              "key, new hotfix ledger) green with the pins untouched")
        shutil.copyfile(pristine_read, read_model)

        # Control 2: one data row moved under the same pins goes red, naming
        # the table.
        with sqlite3.connect(read_model) as conn:
            conn.execute("UPDATE r_items SET name = name || ' (planted)' "
                         "WHERE id = (SELECT min(id) FROM r_items)")
        moved = provenance_anchor(temp, anchors)
        if moved != 1:
            print(f"FAIL contract-numbers self-test: planted read-DB row "
                  f"escaped (rc={moved})")
            return 1
        print("PASS provenance-anchor: a planted read-DB row went red")
        shutil.copyfile(pristine_read, read_model)

        # Control 3: the client sqlite's bytes move while the CSV digest it
        # records for itself does not.
        with sqlite3.connect(client) as conn:
            conn.execute("UPDATE items SET value = 2")
            untouched = conn.execute("SELECT sha256 FROM meta").fetchone()[0]
        if untouched != "unchanged CSV digest":
            print("FAIL contract-numbers self-test: the planted client change "
                  "also moved the CSV digest")
            return 1
        planted = provenance_anchor(temp, anchors)
        if planted != 1:
            print(f"FAIL contract-numbers self-test: planted client sqlite "
                  f"escaped (rc={planted})")
            return 1
        print("PASS provenance-anchor: planted client sqlite went red with its "
              "CSV digest unchanged")
        shutil.copyfile(pristine_client, client)

        # Control 4: a missing database is UNVERIFIED, never PASS.
        read_model.unlink()
        absent = provenance_anchor(temp, anchors)
        if absent != 3:
            print(f"FAIL contract-numbers self-test: a missing sqlite was not "
                  f"an UNVERIFIED exit (rc={absent})")
            return 1
        print("PASS provenance-anchor: a missing sqlite exits 3, not PASS")
        shutil.copyfile(pristine_read, read_model)
        if provenance_anchor(temp, anchors):
            print("FAIL contract-numbers self-test: restored tree did not "
                  "verify")
            return 1
    print("PASS contract-numbers self-test: live +1 caught; hotfix-sweep meta "
          "keys green; planted read-DB row and client sqlite red")
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--contract-self-test", action="store_true")
    parser.add_argument("--provenance-anchor", action="store_true")
    parser.add_argument("--record-anchor", action="store_true",
                        help="write the pin document from the data tree "
                             "(a reviewed commit, not a verification)")
    parser.add_argument("--verify-anchor", action="store_true",
                        help="re-derive the pins through the --record-anchor "
                             "derivation and compare byte-for-byte with the "
                             "blob committed at HEAD (the mirror of "
                             "--provenance-anchor)")
    parser.add_argument("--anchor-self-test", action="store_true",
                        help="the planted defects --verify-anchor must catch "
                             "by name")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get(
        "NOTTHOTT_CONTRACT_HOME", os.environ.get("NOTTHOTT_HOME", ROOT))))
    parser.add_argument("--anchor", type=Path, default=ROOT / "testing/fixtures/data-contract/anchors.json")
    parser.add_argument("--module-dir", default=str(DEFAULT_MODULE))
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--client-fixture", default=str(DEFAULT_CLIENT_FIXTURE))
    parser.add_argument("--read-db", default="",
                        help="override the read model (the default is <fixture>/read.db)")
    parser.add_argument("--live-stats", action="store_true",
                        help="verify all 34 /stats figures against the live read model")
    parser.add_argument("--only", default="",
                        help="comma-separated rules: " + ", ".join(RULES))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.record_anchor:
        return record_anchor(args.home, args.anchor)
    if args.provenance_anchor:
        return provenance_anchor(args.home, args.anchor)
    if args.verify_anchor:
        return verify_anchor(args.home, args.anchor)
    if args.anchor_self_test:
        return anchor_self_test(args)
    if args.contract_self_test:
        return _with_fixture_home(args, contract_self_test)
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
    if args.live_stats:
        read_db = Path(args.read_db) if args.read_db else args.home / DEFAULT_LIVE_READ_DB.relative_to(ROOT)
    else:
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
    if args.live_stats:
        findings = check_live_stats(ctx)
        if selected:
            findings = [finding for finding in findings
                        if finding[0] in selected or finding[0] == "pin"]
        return report(ctx, findings, as_json=args.json,
                      claims=LIVE_STATS_CLAIMS, scanned_pages=("/stats",))
    findings = check(ctx)
    if selected:
        # A pin failure is never filtered: it makes every other answer untrue.
        findings = [finding for finding in findings
                    if finding[0] in selected or finding[0] == "pin"]
    return report(ctx, findings, as_json=args.json)


if __name__ == "__main__":
    sys.exit(main())
