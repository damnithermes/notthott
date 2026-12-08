#!/usr/bin/env python3
"""The per-item repair bill: what a vendor charges to repair it to full durability.

The formula is the client's, verified against live Forever pages in
`wow-site/PAGE-PARITY.md` and hand-checked case by case in
`testing/fixtures/read-build-durability/expected.json`:

    copper = floor(DurabilityCosts[min(item_level, 100)][class/subclass]
                   * max_durability
                   * DurabilityQuality[2 * quality + 2])

The inputs keep their own homes. `max_durability` is the read model's
column, joined there from the sha-verified CMaNGOS `item_template` extract
by `wow_read_build.py` (#271) — the client build carries no per-item maximum
durability. Class, subclass, item level and quality are the client row's
(`client_items.py` through `clientdata.py`), with the knowledge base's item
level and quality behind them when the client row lacks a value. The two
multiplier tables are the client export's `DurabilityCosts.csv` and
`DurabilityQuality.csv`, found the way `icons.py` finds its cache:
`NOTTHOTT_DURABILITY_TABLES` names a build directory, else the newest build
under the client-tables root (resolved through `NOTTHOTT_HOME` when set)
that holds both files.

Every missing input is a named refusal, never a zero bill: a read model
built before the `max_durability` column existed, an extract with no row
for the item, durability tables this checkout does not hold, a client table
that could not be read, a missing class, subclass, item level or quality,
or a zero cost cell / quality multiplier for this item. Items whose class
carries neither weapon nor armor cost columns read `not applicable`.
"""

from __future__ import annotations

import csv
import os
import re
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES_ROOT = (ROOT / "wow-sync" / "databases" / "polestar" / "data"
               / "sources" / "client-tables")

VERSION = re.compile(r"^\d+(\.\d+)*$")

# DurabilityCosts carries a weapon family and an armor family; every other
# item class has no repair cost in the client's own tables.
_FAMILY = {2: "Weapon", 4: "Armor"}


def _version_key(name: str) -> tuple:
    return tuple(int(part) for part in name.split(".") if part.isdigit())


def tables_root() -> Path:
    home = os.environ.get("NOTTHOTT_HOME")
    if home:
        return (Path(home) / "wow-sync" / "databases" / "polestar" / "data"
                / "sources" / "client-tables")
    return TABLES_ROOT


def find_tables_dir(root=None) -> Path | None:
    """The build directory holding both durability tables, or None.

    `NOTTHOTT_DURABILITY_TABLES` names the build directory itself. Otherwise
    the newest build under the tables root that holds both CSVs answers, so
    a checkout without the client export refuses by name instead of reading
    a half-present pair.
    """
    override = os.environ.get("NOTTHOTT_DURABILITY_TABLES")
    if override:
        path = Path(override).expanduser()
        return path if (path / "DurabilityCosts.csv").is_file() \
            and (path / "DurabilityQuality.csv").is_file() else None
    base = Path(root) if root is not None else tables_root()
    if not base.is_dir():
        return None
    builds = [d for d in base.iterdir()
              if d.is_dir() and VERSION.match(d.name)
              and (d / "DurabilityCosts.csv").is_file()
              and (d / "DurabilityQuality.csv").is_file()]
    if not builds:
        return None
    return sorted(builds, key=lambda d: _version_key(d.name))[-1]


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _load_tables(build_dir: Path):
    """(costs by item level, quality multipliers by row id) from the CSVs."""
    costs = {}
    with (build_dir / "DurabilityCosts.csv").open(
            newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            level = _int_or_none(row.get("ID"))
            if level is None:
                continue
            costs[level] = {key: _int_or_none(value)
                            for key, value in row.items() if key != "ID"}
    quality = {}
    with (build_dir / "DurabilityQuality.csv").open(
            newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            row_id = _int_or_none(row.get("ID"))
            data = row.get("Data")
            if row_id is None or data is None:
                continue
            try:
                quality[row_id] = Fraction(str(data).strip())
            except (ValueError, ZeroDivisionError):
                continue
    return costs, quality


_TABLES_CACHE: dict = {}


def _tables():
    """The loaded multiplier tables for the resolved build, or None."""
    build_dir = find_tables_dir()
    if build_dir is None:
        return None, None
    key = str(build_dir)
    if key not in _TABLES_CACHE:
        try:
            _TABLES_CACHE[key] = (build_dir, _load_tables(build_dir))
        except (OSError, csv.Error):
            _TABLES_CACHE[key] = (build_dir, None)
    return _TABLES_CACHE[key]


def _refused(text):
    return {"priced": False, "text": text}


def answer(item_id, *, durability, client_status, client_row, kb_item,
           built_at, client_build=""):
    """One item's repair answer: a computed bill or a named refusal.

    `durability` is `search.max_durability`'s document (`present` says the
    read model carries the column at all). `client_row` is the `clientdata`
    item dict; `kb_item` is the knowledge base row behind it. The refusal
    steps run in the order the hand-checked fixture pins them: stale model,
    unrecorded durability, unreadable inputs, then the arithmetic.
    """
    stamp = built_at or "unrecorded"
    durability = durability or {"present": False, "value": None}
    if not durability.get("present"):
        return _refused(
            f"Repair cost unknown: repair cost not in this read-model "
            f"snapshot (built_at {stamp}); the durability extraction "
            f"landed (#271), rebuild pending.")
    max_durability = _int_or_none(durability.get("value"))
    if max_durability is None or max_durability <= 0:
        return _refused(
            f"No repair cost is computed: no max durability is recorded "
            f"for this item in the read model (built_at {stamp}), so no "
            f"repair cost is computed.")
    build_dir, tables = _tables()
    if build_dir is None or tables is None:
        return _refused(
            f"No repair cost is computed: the client's durability tables "
            f"(DurabilityCosts, DurabilityQuality) are not in this "
            f"checkout under {tables_root()}, so no repair cost is "
            f"computed here.")
    costs, quality_table = tables
    if client_status == "unavailable":
        return _refused(
            "No repair cost is computed: the game client's item table "
            "could not be read here, so no repair cost is computed.")
    row = client_row or {}
    kb = kb_item or {}
    class_id = _int_or_none(row.get("class_id"))
    subclass_id = _int_or_none(row.get("subclass_id"))
    if class_id is None or subclass_id is None:
        return _refused(
            "No repair cost is computed: the class and subclass this "
            "calculation needs are not recorded for this item in the game "
            "client's table, so no repair cost is computed.")
    item_level = _int_or_none(row.get("item_level"))
    if item_level is None:
        item_level = _int_or_none(kb.get("item_level"))
    if item_level is None:
        return _refused(
            "No repair cost is computed: the item level this calculation "
            "needs is not recorded for this item, so no repair cost is "
            "computed.")
    quality = _int_or_none(row.get("quality"))
    if quality is None:
        quality = _int_or_none(kb.get("quality"))
    if quality is None:
        return _refused(
            "No repair cost is computed: the quality this calculation "
            "needs is not recorded for this item, so no repair cost is "
            "computed.")
    family = _FAMILY.get(class_id)
    if family is None:
        return _refused(
            "No repair cost applies: the client's durability tables carry "
            "weapon and armor cost columns only, so this item kind has no "
            "repair cost.")
    level_row = min(item_level, 100)
    cost_row = costs.get(level_row)
    if cost_row is None:
        return _refused(
            f"No repair cost is computed: the client's durability cost "
            f"row for item level {level_row} ({build_dir.name}) is not "
            f"recorded, so no repair cost is computed.")
    cost_field = f"{family}SubClassCost_{subclass_id}"
    cost = cost_row.get(cost_field)
    if cost is None:
        return _refused(
            f"No repair cost is computed: the client's {cost_field} "
            f"({build_dir.name}) is not recorded for this subclass, so "
            f"no repair cost is computed.")
    if cost == 0:
        return _refused(
            f"No repair cost is computed: the client's {cost_field} at "
            f"item level {level_row} ({build_dir.name}) is 0, so no "
            f"repair bill is proven for this item.")
    quality_row = 2 * quality + 2
    multiplier = quality_table.get(quality_row)
    if multiplier is None or multiplier == 0:
        return _refused(
            f"No repair cost is computed: the client's durability "
            f"quality multiplier for quality {quality} ({build_dir.name}) "
            f"is not recorded or is zero, so no repair cost is computed.")
    copper = int(Fraction(cost) * max_durability * multiplier)
    return {
        "priced": True,
        "bill_copper": copper,
        "cost_field": cost_field,
        "cost": cost,
        "quality_multiplier": str(multiplier),
        "quality_row": quality_row,
        "max_durability": max_durability,
        "item_level": item_level,
        "quality": quality,
        "class_id": class_id,
        "subclass_id": subclass_id,
        "tables_build": build_dir.name,
        "client_build": client_build or "",
    }
