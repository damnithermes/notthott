#!/usr/bin/env python3
"""ah_contract.py — the one reader over ah_cache.db for every auction tool.

Prices, freshness, depth and provenance travel together. Callers pass the
resolved scope from `ah_settings.py`; this module answers with the snapshot for
that market and player, or refuses by name:

  missing_snapshot      no cache file, an unwritten cache, or no listings
  stale_snapshot        the oldest source is older than the freshness bound
  market_mismatch       the cache was written for another market_key
  no_player_snapshot    no profession row for the resolved character slug
  refused_schema        the cache shape drifted (table, column or meta key)
  missing_dependency    the DB namespace (`db_paths`) is not bootstrapped
  bad_max_age / bad_now a malformed freshness bound or replay instant

Nothing here names a player, house, ruleset or cut: scope is a parameter, and
the same code reads any market and any character.

Vendor economics (what a vendor pays, what it charges, the item's quality, stack
size and class) are a *client* fact, not a market price: ItemSparse is the
evidence and wow-sync's `client_items.py` is its only loader. They travel in a
`vendor` block, never as a substitute for `ah_listings` prices. The table is read
by running that loader as its documented CLI (`client_table_cli.py`), one call
per page and cached for the run; the document's `client_table` block says which
build was read, or names the refusal when this host has no table.

Usage:
  python3 ah_contract.py                       # snapshot summary, JSON
  python3 ah_contract.py --items                # + per-item depth blocks
  python3 ah_contract.py --item 1081 --item 2585
  python3 ah_contract.py --max-age-minutes 25
  python3 ah_contract.py --now 2026-12-03T05:00:00Z   # replay freshness
  python3 ah_contract.py --fixture-db /tmp/canary.db  # materialise the canary
  python3 ah_contract.py --self-test
  python3 ah_contract.py --replay testing/fixtures/auction-readers/ah-contract-expected.json
  python3 ah_contract.py --check-bindings
  python3 ah_contract.py --header
  python3 ah_contract.py --deopt

Output is deterministic JSON (sorted keys, integer copper); two reads of the
same cache at the same --now are byte-identical. Exit codes: 0 ok, 2 usage,
3 refused (named code in JSON), 1 operational failure (stderr, for cron).
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import absent
import ah_settings
import client_table_cli

SCHEMA = "wow-auction-snapshot/1"
FIXTURE_SCHEMA = "wow-auction-snapshot-fixture/1"
STAMP = "%Y%m%dT%H%M%SZ"
DEFAULT_MAX_AGE_MIN = 180
DEPTH_SHARE = (15, 100)
KINDS = {"houses": "h", "commodities": "c"}
SOURCE_ORDER = ("houses", "commodities", "professions")
REQUIRED_TABLES = {
    "ah_listings": ("item_id", "unit_price", "qty", "source"),
    "meta": ("key", "value"),
}
REQUIRED_META = ("retrieved_at", "market_key", "character",
                 "houses_url", "commodities_url")
ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "testing/fixtures/ah-contract/snapshot-canary.json"
SCRIPT_REL = "wow-auction/router/scripts/ah_contract.py"

# The reads and writes of the answer, mirroring ah_history.py's shape. Every
# `varies: True` read is proved by --check-bindings: a sentinel value on that
# read must move the snapshot, at exactly the expected field. `scope`, `now`,
# `max_age_minutes` and `item_filter` are request reads (settings/flags);
# `cache_db` and `client_tables` are source reads. check_writes() fails when
# the emitted snapshot's fields drift from this table.
BINDINGS = {
    "reads": {
        "cache_db": {"kind": "source", "varies": True,
                     "why": "the named cache's listing/meta/profession rows are the snapshot; another cache answers another market and depth"},
        "scope": {"kind": "request", "varies": True,
                  "why": "resolved settings pick market_key and character; another scope refuses by name or reads that player"},
        "now": {"kind": "request", "varies": True,
                "why": "--now is the instant every freshness age is measured at"},
        "max_age_minutes": {"kind": "request", "varies": True,
                            "why": "the freshness bound gates stale_snapshot and is recorded in freshness.max_age_seconds"},
        "item_filter": {"kind": "request", "varies": True,
                        "why": "--item/--items selects which depth blocks (and vendor lookups) the snapshot carries"},
        "client_tables": {"kind": "source", "varies": True,
                          "why": "the client table build behind vendor blocks and the client_table provenance block"},
    },
    "writes": {
        "snapshot": ["cache", "freshness", "header", "market", "schema", "scope", "sources"],
        "snapshot_with_items": ["cache", "client_table", "freshness", "header", "items",
                                "market", "schema", "scope", "sources"],
        "freshness": ["age_seconds", "max_age_seconds", "now", "oldest_source", "retrieved_at"],
        "market": ["items", "listings", "max_unit", "min_unit", "units"],
        "market_source_rows": ["age_seconds", "inherited", "items", "listings", "max_unit",
                               "min_unit", "retrieved_at", "units", "url"],
        "profession_source": ["age_seconds", "character", "inherited", "known_recipes",
                              "known_state", "professions", "retrieved_at", "url"],
        "item_rows": ["item_id", "listings", "units", "min_unit", "median_unit",
                      "market_unit", "max_unit"],
    },
}

_BUILD_CACHE = {}


def _git_build():
    """Short HEAD of this checkout, cached for the run; \"unknown\" off-tree."""
    if "build" not in _BUILD_CACHE:
        try:
            got = subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                capture_output=True, text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            got = ""
        _BUILD_CACHE["build"] = got or "unknown"
    return _BUILD_CACHE["build"]


def _rel(path):
    """A repo-relative path for the header, never a literal home path."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except (ValueError, OSError):
        return Path(path).name


def _iso_stamp(text):
    """ISO instant for a cache STAMP; the stamp itself when it does not parse."""
    try:
        return parse_stamp(text, "meta stamp").strftime("%Y-%m-%dT%H:%M:%SZ")
    except ah_settings.Refusal:
        return str(text)


def standalone_header():
    """Provenance without a read, for --header in a bare checkout.

    The snapshot-stamp header (make_header) needs the staged db_paths tree,
    which a fresh CI checkout does not have; --header must still answer.
    Here the stamps are the tool's own: build from git, checked at this
    file's mtime, generated now. A normal run's header keeps the snapshot
    stamps, which are the priced content's age, not the tool's.
    """
    stamp = datetime.fromtimestamp(Path(__file__).stat().st_mtime, timezone.utc)
    return {
        "source": SCRIPT_REL,
        "build": _git_build(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "content_checked_at": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "age_basis": "tool file mtime (standalone --header; no snapshot read)",
    }


def make_header(db, moment, sources, *, item_ids=None, include_items=False,
                max_age_minutes=None):
    """Provenance for the snapshot: where it came from and when it was read.

    `generated_at` is the read's own instant (the --now freshness is measured
    at), never a second clock read; `content_checked_at` is the newest source
    stamp in the cache, converted from the writer's STAMP encoding.
    """
    stamps = [block.get("retrieved_at") for block in (sources or {}).values()]
    checked = max(stamps) if stamps else None
    return {
        "source": SCRIPT_REL,
        "build": _git_build(),
        "generated_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "content_checked_at": _iso_stamp(checked) if checked else "unrecorded",
        "cache": _rel(db),
        "bindings": {
            "db": _rel(db),
            "item_ids": sorted({int(i) for i in item_ids}) if item_ids else None,
            "include_items": bool(include_items),
            "max_age_minutes": max_age_minutes,
            "now": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    }


# `nulls` is the reason channel (`absent.null`): metadata beside a null value,
# not a data field. It is present only when something is nulled, so a field-set
# comparison removes it; a renamed, dropped or extra data field still fails.
NULL_REASONS = "nulls"


def _fields(block):
    """The data fields of one block, with the `nulls` reason map removed."""
    return set((block or {}).keys()) - {NULL_REASONS}


def check_writes(data):
    """Named problems when the snapshot's fields drift from BINDINGS."""
    problems = []
    top = tuple(data.keys())
    if set(top) == set(BINDINGS["writes"]["snapshot"]):
        pass
    elif set(top) == set(BINDINGS["writes"]["snapshot_with_items"]):
        pass
    else:
        problems.append(f"snapshot keys {sorted(top)} drifted from BINDINGS")
        return problems
    for block, fields in (("freshness", BINDINGS["writes"]["freshness"]),
                          ("market", BINDINGS["writes"]["market"])):
        if _fields(data.get(block)) != set(fields):
            problems.append(f"{block} fields drifted from BINDINGS: "
                            f"{sorted((data.get(block) or {}).keys())}")
    sources = data.get("sources") or {}
    for kind in ("houses", "commodities"):
        if _fields(sources.get(kind)) != set(BINDINGS["writes"]["market_source_rows"]):
            problems.append(f"sources.{kind} fields drifted from BINDINGS")
    if _fields(sources.get("professions")) != set(BINDINGS["writes"]["profession_source"]):
        problems.append("sources.professions fields drifted from BINDINGS")

    core = set(BINDINGS["writes"]["item_rows"])
    for row in data.get("items") or []:
        if not core <= set(row.keys()) or set(row.keys()) - core - {"vendor", NULL_REASONS}:
            problems.append(f"item row fields drifted from BINDINGS: {sorted(row.keys())}")
            break
    return problems

# The client's item table is reference data wow-sync exports by build. This
# module reads it by running wow-sync's own resolver as its documented CLI
# (`client_table_cli.py`): the module boundary forbids importing a neighbour, and
# a CLI keeps the contract to a JSON document and an exit code instead of a
# sibling directory's layout. The path below is the export's *data* path, not a
# module path, and pins the child to the table that ships in this checkout.
# The client export is a local install's (ATTRIBUTION.md), so the path can be
# pointed elsewhere: the gates and the stress read the committed fixture build.
CLIENT_TABLES = Path(os.environ.get("NOTTHOTT_CLIENT_TABLES")
                     or ROOT / "wow-sync/databases/polestar/data/sources/client-tables")
_VENDOR = {}           # item id -> the client's row, for this run
_VENDOR_ABSENT = set() # ids the run asked the table for and it does not hold
_VENDOR_TABLE = None   # the one table build this run read
_VENDOR_ERROR = None   # the CLI's named refusal, remembered once


# ------------------------------------------------------------------- helpers
def utc_now():
    return datetime.now(timezone.utc)


def parse_stamp(text, where):
    """A cache stamp is the writer's `%Y%m%dT%H%M%SZ`; anything else is drift."""
    try:
        return datetime.strptime(str(text), STAMP).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise ah_settings.Refusal(
            "refused_schema", f"{where} is not a {STAMP} stamp: {text!r}")


def parse_now(text):
    """Accept an ISO-8601 instant, `Z` or explicit offset, for replay/tests."""
    raw = str(text).strip()
    candidate = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        moment = datetime.fromisoformat(candidate)
    except ValueError:
        raise ah_settings.Refusal(
            "bad_now", f"--now must be ISO-8601 such as 2026-12-03T05:00:00Z, got {text!r}")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def resolve_max_age(value=None):
    """Freshness bound in minutes: explicit value > $WOW_AUCTION_MAX_AGE_MIN > 180."""
    raw = value
    if raw is None:
        raw = os.environ.get("WOW_AUCTION_MAX_AGE_MIN")
        if raw in (None, ""):
            return float(DEFAULT_MAX_AGE_MIN)
    try:
        minutes = float(raw)
    except (TypeError, ValueError):
        raise ah_settings.Refusal(
            "bad_max_age", f"freshness bound must be a number of minutes, got {raw!r}")
    if minutes < 0:
        raise ah_settings.Refusal(
            "bad_max_age", f"freshness bound must be >= 0, got {minutes}")
    return minutes


def age_seconds(stamp, now):
    return max(0, int((now - stamp).total_seconds()))


def median_int(values):
    ordered = sorted(values)
    count = len(ordered)
    if not count:
        return None
    if count % 2:
        return int(ordered[count // 2])
    return int((ordered[count // 2 - 1] + ordered[count // 2]) // 2)


def market_unit(offers, share=DEPTH_SHARE):
    """Unit price of the cheapest `share` of units, not the cheapest listing.

    One 1-copper posting does not set the price of a book holding 20,000 units;
    the weighted average of the cheapest 15% of units does.
    """
    units = sum(qty for _unit, qty, *_ in offers)
    if not units:
        return None
    target = max(1, -(-units * share[0] // share[1]))
    filled = spent = 0
    for unit, qty, *_ in offers:
        take = min(int(qty), target - filled)
        spent += take * int(unit)
        filled += take
        if filled >= target:
            break
    return spent // filled if filled else None


def depth_block(offers):
    """Listing-level depth for one item's sorted offer list."""
    if not offers:
        return {"listings": 0, "units": 0, "min_unit": None, "median_unit": None,
                "market_unit": None, "max_unit": None}
    return {
        "listings": len(offers),
        "units": sum(int(qty) for _unit, qty, *_ in offers),
        "min_unit": int(offers[0][0]),
        "median_unit": median_int([int(unit) for unit, *_ in offers]),
        "market_unit": market_unit(offers),
        "max_unit": int(offers[-1][0]),
    }


def cost_for(offers, need):
    """Cheapest copper for `need` units from a sorted offer list, or None."""
    left, cost = int(need), 0
    for unit, qty, *_ in offers:
        take = min(left, int(qty))
        cost += take * int(unit)
        left -= take
        if left <= 0:
            return cost
    return None


# ------------------------------------------------------- vendor (client table)
def vendor_prefetch(item_ids):
    """Read the client rows for `item_ids` in one CLI call, cached for the run.

    Client tables are reference data, not a market: a checkout or harness
    without them loses the vendor column, never a plan. So a refusal is kept as
    a value (`vendor_table_state` reports the CLI's own code) instead of raised
    through an auction read. One call answers the whole page; a run that asks for
    no item rows never pays for it. An id the table does not hold is remembered
    as absent, so a page full of ids the build cannot name still costs one call.
    """
    global _VENDOR_TABLE, _VENDOR_ERROR
    if _VENDOR_ERROR is not None:
        return
    wanted = {int(item_id) for item_id in item_ids}
    missing = sorted(wanted - set(_VENDOR) - _VENDOR_ABSENT)
    if not missing:
        return
    try:
        table = client_table_cli.resolve(missing, tables_root=CLIENT_TABLES)
    except client_table_cli.ClientTableRefusal as exc:
        _VENDOR_ERROR = exc
        return
    _VENDOR_TABLE = table
    _VENDOR.update(table.records)
    _VENDOR_ABSENT.update(set(missing) - set(table.records))


def vendor_table_state():
    """Where the vendor numbers came from, or the CLI's refusal by name.

    None when this run never asked the client table. `ok: false` is a fact about
    this host (no table, a moved resolver), never about the item.
    """
    if _VENDOR_ERROR is not None:
        return {"ok": False, "refused": _VENDOR_ERROR.code,
                "detail": _VENDOR_ERROR.detail}
    if _VENDOR_TABLE is None:
        return None
    return {"ok": True, "build": _VENDOR_TABLE.build, "rows": _VENDOR_TABLE.rows}


def reset_vendor_cache():
    """Forget the run's client-table answer; a harness reads the table twice."""
    global _VENDOR_TABLE, _VENDOR_ERROR
    _VENDOR.clear()
    _VENDOR_ABSENT.clear()
    _VENDOR_TABLE = _VENDOR_ERROR = None


def vendor_block(item_id):
    """Vendor economics for one item, or None when the client cannot answer.

    `sell_copper` is what a vendor pays for the item; `buy_copper` is what a
    vendor charges. Both are *vendor* prices and neither is a market price:
    liquidity and sale figures still come from `ah_listings`.

    The table stores 0 for "a vendor will not take this" (and for "no vendor
    sells it"), so a zero price is rendered as an absent key, never as a 0g
    quote. A row the table does not hold — including its TACT-encrypted rows —
    has no block at all. `stackable` appears only when the item actually
    stacks; the client's 0/1 says "it does not", which is no stack size to show.
    """
    if _VENDOR_ERROR is not None:
        return None
    item_id = int(item_id)
    # A miss is a question, not an answer: the run may already hold a table and
    # simply not this row. Ask for the id once, then believe the table — an id
    # it does not hold is remembered as absent so repeats cost no subprocess.
    if item_id not in _VENDOR and item_id not in _VENDOR_ABSENT:
        vendor_prefetch([item_id])
    record = _VENDOR.get(item_id)
    if record is None:
        return None
    block = {"table_build": _VENDOR_TABLE.build if _VENDOR_TABLE else ""}
    quality = record.get("quality")
    if _is_int(quality):
        block["quality"] = quality
    for column, key in (("sell_price", "sell_copper"),
                        ("buy_price", "buy_copper")):
        value = record.get(column)
        if _is_int(value) and value > 0:
            block[key] = value
    stackable = record.get("stackable")
    if _is_int(stackable) and stackable > 1:
        block["stackable"] = stackable
    for key in ("class_id", "subclass_id"):
        value = record.get(key)
        if _is_int(value):
            block[key] = value
    return block if len(block) > 1 else None


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


# --------------------------------------------------------------------- cache
def connect(db):
    """Open the cache read-only; a missing or unreadable file is a named refusal."""
    path = Path(db)
    if not path.is_file():
        raise ah_settings.Refusal(
            "missing_snapshot", f"no AH cache at {path}; run wow_ah_sync.py")
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=30)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
    except sqlite3.Error as exc:
        raise ah_settings.Refusal(
            "missing_snapshot", f"cannot read AH cache {path}: {exc}")
    return con


def check_cache_schema(con):
    """Refuse `refused_schema` when the writer's shape drifted under the reader."""
    tables = {row[0] for row in
              con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not tables:
        raise ah_settings.Refusal(
            "missing_snapshot", "AH cache has no tables; run wow_ah_sync.py")
    for table, columns in REQUIRED_TABLES.items():
        if table not in tables:
            raise ah_settings.Refusal(
                "refused_schema",
                f"AH cache has no {table} table; run wow_ah_sync.py to rewrite it")
        present = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        missing = sorted(set(columns) - present)
        if missing:
            raise ah_settings.Refusal(
                "refused_schema",
                f"AH cache {table} misses {', '.join(missing)}; the reader needs "
                "item_id, unit_price, qty and source per listing")
    return True


def _cache_meta(con, db):
    meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
    missing = [key for key in REQUIRED_META if not meta.get(key)]
    if missing:
        raise ah_settings.Refusal(
            "refused_schema",
            f"AH cache {Path(db).name} meta misses {', '.join(missing)}; a cache "
            "without a retrieval stamp or market key is not live data")
    return meta


def _source_counts(con):
    """source code -> (listings, units, items, min_unit, max_unit)."""
    out = {}
    for code, listings, units, items, min_unit, max_unit in con.execute(
            "SELECT source, COUNT(*), COALESCE(SUM(qty), 0), COUNT(DISTINCT item_id), "
            "MIN(unit_price), MAX(unit_price) FROM ah_listings GROUP BY source"):
        out[code] = (listings, units, items, min_unit, max_unit)
    return out


def _load_items(con, item_ids=None):
    """item_id -> sorted [(unit_price, qty, source)], deterministic order."""
    query = "SELECT item_id, unit_price, qty, source FROM ah_listings"
    params = ()
    ids = sorted({int(i) for i in item_ids}) if item_ids else []
    if ids:
        query += " WHERE item_id IN (" + ",".join("?" * len(ids)) + ")"
        params = tuple(ids)
    query += " ORDER BY item_id, unit_price, qty, source"
    out = {}
    for item_id, unit, qty, source in con.execute(query, params):
        out.setdefault(int(item_id), []).append((int(unit), int(qty), source))
    return out


def _parse_professions(payload_text, character):
    """(known recipes by folded name, profession summary) from the OAuth payload."""
    try:
        doc = json.loads(payload_text)
    except (TypeError, ValueError):
        raise ah_settings.Refusal(
            "refused_schema",
            f"profession payload for {character} is not JSON; re-run wow_ah_sync.py")
    body = doc.get("data") if isinstance(doc, dict) and isinstance(doc.get("data"), dict) else doc
    if not isinstance(body, dict):
        raise ah_settings.Refusal(
            "refused_schema", f"profession payload for {character} is not an object")
    primaries, secondaries = body.get("primaries"), body.get("secondaries")
    if not isinstance(primaries, list) or not isinstance(secondaries, list):
        raise ah_settings.Refusal(
            "refused_schema",
            f"profession payload for {character} has no primaries/secondaries lists")
    known, summary, recorded = {}, [], True
    for group in primaries + secondaries:
        if not isinstance(group, dict):
            raise ah_settings.Refusal(
                "refused_schema", f"profession entry for {character} is not an object")
        profession = group.get("profession") or {}
        skill = cap = 0
        recipes = 0
        tiers = group.get("tiers")
        # A tier without a `known_recipes` key is the payload declining to
        # answer, not the character knowing nothing: the two must not read the
        # same, because every screen downstream turns "known none" into "learn
        # needed". A group with no tier at all answered nothing either.
        group_recorded = (isinstance(tiers, list) and bool(tiers)
                          and all(isinstance(tier, dict)
                                  and "known_recipes" in tier for tier in tiers))
        recorded = recorded and group_recorded
        for tier in tiers or []:
            skill = max(skill, int(tier.get("skill_points") or 0))
            cap = max(cap, int(tier.get("max_skill_points") or 0))
            for recipe in tier.get("known_recipes") or []:
                name, recipe_id = recipe.get("name"), recipe.get("id")
                if name and recipe_id is not None:
                    known[str(name).casefold()] = int(recipe_id)
                    recipes += 1
        summary.append({"name": profession.get("name") or "unknown",
                        "skill": skill, "max_skill": cap,
                        "known_recipes": recipes if group_recorded else None})
    summary.sort(key=lambda p: (p["name"], p["skill"], p["max_skill"]))
    return known, summary, recorded


def _player_professions(con, character):
    """(known, summary, retrieved_at, url) for one slug; never another player's."""
    exists = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='player_professions'"
    ).fetchone()
    if not exists:
        raise ah_settings.Refusal(
            "no_player_snapshot",
            f"AH cache has no player_professions table; run wow_ah_sync.py "
            f"--character {character}")
    row = con.execute(
        "SELECT payload, retrieved_at, url FROM player_professions WHERE character=?",
        (character,)).fetchone()
    if row is None:
        raise ah_settings.Refusal(
            "no_player_snapshot",
            f"no cached profession snapshot for {character}; run wow_ah_sync.py "
            f"--character {character}")
    if not row[2]:
        raise ah_settings.Refusal(
            "refused_schema",
            f"player_professions.{character} has no url; provenance is required")
    known, summary, recorded = _parse_professions(row[0], character)
    return known, summary, recorded, row[1], str(row[2])


class Snapshot:
    """Validated snapshot for one scope: JSON-safe data plus price lookups."""

    __slots__ = ("data", "offers", "known", "known_state")

    def __init__(self, data, offers=None, known=None, known_state="recorded"):
        self.data = data
        self.offers = offers or {}
        self.known = known or {}
        # "recorded" means the profession payload answered with its recipe
        # lists; "absent" means it did not, and an empty `known` is then a
        # missing answer rather than a measured zero.
        self.known_state = known_state

    def __getitem__(self, key):
        return self.data[key]

    def as_json(self):
        return json.dumps(self.data, indent=2, sort_keys=True, default=str) + "\n"


def read(cfg, db_path=None, now=None, max_age_minutes=None, with_offers=False,
         item_ids=None, include_items=False):
    """The snapshot for `cfg`'s market+player scope, or a named refusal."""
    moment = now if isinstance(now, datetime) else (parse_now(now) if now else utc_now())
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    max_age = resolve_max_age(max_age_minutes)
    db = Path(db_path) if db_path is not None else ah_settings.ah_db()

    con = connect(db)
    try:
        check_cache_schema(con)
        meta = _cache_meta(con, db)
        cached_key = str(meta["market_key"])
        scope_key = ah_settings.market_key(cfg)
        if cached_key != scope_key:
            raise ah_settings.Refusal(
                "market_mismatch",
                f"AH cache {Path(db).name} holds {cached_key}, scope resolves to "
                f"{scope_key}; run wow_ah_sync.py for this scope")

        counts = _source_counts(con)
        listings_total = sum(block[0] for block in counts.values())
        if not listings_total:
            raise ah_settings.Refusal(
                "missing_snapshot",
                f"AH cache {Path(db).name} holds no listings for {cached_key}; "
                "run wow_ah_sync.py")
        market_row = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(qty), 0), COUNT(DISTINCT item_id), "
            "MIN(unit_price), MAX(unit_price) FROM ah_listings").fetchone()

        sources = {}
        for kind in ("houses", "commodities"):
            stamp_key = f"{kind}_retrieved_at"
            inherited = not meta.get(stamp_key)
            stamp = parse_stamp(meta[stamp_key] if not inherited else meta["retrieved_at"],
                                f"meta.{stamp_key if not inherited else 'retrieved_at'}")
            listings, units, items, min_unit, max_unit = counts.get(
                KINDS[kind], (0, 0, 0, None, None))
            sources[kind] = {
                "age_seconds": age_seconds(stamp, moment),
                "inherited": inherited,
                "items": int(items),
                "listings": int(listings),
                "max_unit": max_unit,
                "min_unit": min_unit,
                "retrieved_at": stamp.strftime(STAMP),
                "units": int(units),
                "url": str(meta[f"{kind}_url"]),
            }

        character = str(cfg["player"]["character"])
        known, summary, recorded, prof_stamp_text, prof_url = _player_professions(
            con, character)
        prof_stamp = parse_stamp(prof_stamp_text,
                                 f"player_professions.{character}.retrieved_at")
        sources["professions"] = {
            "age_seconds": age_seconds(prof_stamp, moment),
            "character": character,
            "inherited": False,
            # A count of zero and "the payload did not list the recipes" are
            # different facts; `known_state` is which one this is, and a null
            # count has no value at all.
            "known_recipes": len(known) if recorded else None,
            "known_state": "recorded" if recorded else "absent",
            "professions": summary,
            "retrieved_at": prof_stamp.strftime(STAMP),
            "url": prof_url,
        }
        if not recorded:
            absent.null(sources["professions"], "known_recipes", "no_data")

        oldest = max(SOURCE_ORDER, key=lambda kind: sources[kind]["age_seconds"])
        oldest_age = sources[oldest]["age_seconds"]
        if oldest_age > max_age * 60:
            raise ah_settings.Refusal(
                "stale_snapshot",
                f"{oldest} snapshot {sources[oldest]['retrieved_at']} is "
                f"{oldest_age // 60} min old, past the {int(max_age)} min bound; "
                "run wow_ah_sync.py (or raise --max-age-minutes deliberately)")

        items = None
        offers = {}
        if with_offers or item_ids or include_items:
            offers = _load_items(con, item_ids)
            if item_ids or include_items:
                wanted = sorted({int(i) for i in item_ids}) if item_ids else sorted(offers)
                # One CLI call for the whole page: the vendor facts are a client
                # table build, so the run pays for it once.
                vendor_prefetch(wanted)
                items = []
                for item_id in wanted:
                    block = {"item_id": item_id,
                             **depth_block(offers.get(item_id, []))}
                    vendor = vendor_block(item_id)
                    if vendor is not None:
                        block["vendor"] = vendor
                    items.append(block)
    finally:
        con.close()

    header = make_header(db, moment, sources, item_ids=item_ids,
                         include_items=include_items, max_age_minutes=max_age)
    data = {
        "cache": {"path": str(db), "meta": {key: meta[key] for key in sorted(meta)}},
        "header": header,
        "freshness": {
            "age_seconds": oldest_age,
            "max_age_seconds": int(max_age * 60),
            "now": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "oldest_source": oldest,
            "retrieved_at": sources[oldest]["retrieved_at"],
        },
        "market": {
            "items": int(market_row[2]),
            "listings": int(market_row[0]),
            "max_unit": market_row[4],
            "min_unit": market_row[3],
            "units": int(market_row[1]),
        },
        "schema": SCHEMA,
        "scope": {
            "budget_copper": cfg["budget_copper"],
            "budget_g": cfg["budget_g"],
            "market": cfg["market"],
            "market_key": scope_key,
            "player": cfg["player"],
            "settings_file": cfg["settings_file"],
            "sources": cfg["sources"],
            "warnings": cfg["warnings"],
        },
        "sources": sources,
    }
    if items is not None:
        data["items"] = items
        # Provenance for the vendor column: the build it was read from, or the
        # CLI's refusal by name. Absent when this read asked for no item rows.
        client_table = vendor_table_state()
        if client_table is not None:
            data["client_table"] = client_table
    problems = check_writes(data)
    if problems:
        raise RuntimeError("snapshot fields drifted from BINDINGS: " + "; ".join(problems))
    return Snapshot(data, offers=offers, known=known,
                    known_state="recorded" if recorded else "absent")


# ---------------------------------------------------------------- one source
# The gate: only this module may open ah_listings, and no pipeline script may
# read TSM auction prices or glob the dated snapshot archive as prices.
ONE_SOURCE_RULES = (
    ("ah_listings", re.compile(r"ah_listings")),
    ("tsm_prices", re.compile(r"tsm_prices")),
    ("dated archive", re.compile(r"_(?:houses|commodities)\.json")),
)
ONE_SOURCE_ALLOWED = {
    "ah_contract.py": {"ah_listings", "tsm_prices", "dated archive"},
    "wow_api_refresh.py": {"dated archive"},
}


def scan_one_source(directory=None):
    """Findings for any script that bypasses the reader; empty list is clean."""
    directory = Path(directory or Path(__file__).resolve().parent)
    findings = []
    for path in sorted(directory.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        allowed = ONE_SOURCE_ALLOWED.get(path.name, set())
        for label, pattern in ONE_SOURCE_RULES:
            if label in allowed:
                continue
            for match in pattern.finditer(text):
                findings.append({"file": path.name,
                                 "line": text.count("\n", 0, match.start()) + 1,
                                 "rule": label})
    return findings


# ------------------------------------------------------------------- fixture
def load_fixture(path=None):
    path = Path(path or FIXTURE)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ah_settings.Refusal("missing_fixture", f"cannot read fixture {path}: {exc}")
    except ValueError as exc:
        raise ah_settings.Refusal("missing_fixture", f"fixture {path} is not JSON: {exc}")


def build_fixture(doc, path):
    """Materialise a fixture document as a cache shaped like ah_store writes it."""
    if doc.get("schema") not in (None, FIXTURE_SCHEMA):
        raise ah_settings.Refusal(
            "missing_fixture",
            f"fixture schema {doc.get('schema')!r}, expected {FIXTURE_SCHEMA!r}")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE ah_listings (item_id INTEGER NOT NULL, "
                    "unit_price INTEGER NOT NULL, qty INTEGER NOT NULL, "
                    "source TEXT NOT NULL)")
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        con.execute("CREATE TABLE player_professions (character TEXT PRIMARY KEY, "
                    "payload TEXT NOT NULL, retrieved_at TEXT NOT NULL, url TEXT)")
        con.executemany("INSERT INTO ah_listings (item_id, unit_price, qty, source) "
                        "VALUES (?, ?, ?, ?)", [tuple(row) for row in doc["listings"]])
        con.executemany("INSERT INTO meta (key, value) VALUES (?, ?)",
                        [(str(k), str(v)) for k, v in doc["meta"].items()])
        for character, row in (doc.get("players") or {}).items():
            con.execute("INSERT INTO player_professions "
                        "(character, payload, retrieved_at, url) VALUES (?, ?, ?, ?)",
                        (character, json.dumps(row["payload"], sort_keys=True),
                         row["retrieved_at"], row.get("url", "")))
        con.commit()
    finally:
        con.close()
    return path


# ---------------------------------------------------------------------- gates
def _subset_problems(got, want, path=""):
    """Problems where a hand-derived expectation is not a subset of the answer."""
    problems = []
    if isinstance(want, dict):
        if not isinstance(got, dict):
            return [f"{path or 'root'}: want object, got {type(got).__name__}"]
        for key, sub in want.items():
            where = f"{path}.{key}" if path else str(key)
            if key not in got:
                problems.append(f"{where}: missing (want {sub!r})")
            else:
                problems.extend(_subset_problems(got[key], sub, where))
    elif isinstance(want, list):
        if not isinstance(got, list) or len(got) != len(want):
            return [f"{path}: want list of {len(want)}, got {got!r}"]
        for index, sub in enumerate(want):
            problems.extend(_subset_problems(got[index], sub, f"{path}[{index}]"))
    elif got != want:
        problems.append(f"{path}: got {got!r}, want {want!r}")
    return problems


def replay(expectation_path):
    """Replay the committed canary cache against a hand-derived expectation.

    The fixture holds rows a human computed from
    `testing/fixtures/ah-contract/snapshot-canary.json` (see its `source`
    text); it never holds this reader's own output. The cache is materialised
    in a temp dir and read at the fixture's pinned `--now`, with the committed
    client-table fixture build, exactly as `--self-test` does.
    """
    expectation_path = Path(expectation_path)
    if not expectation_path.is_file():
        print(f"replay: cannot open expectation {expectation_path}", file=sys.stderr)
        return 2
    try:
        exp = json.loads(expectation_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        print(f"replay: expectation is not JSON: {exc}", file=sys.stderr)
        return 2
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    want = exp.get("expected") or {}
    moment = parse_now(exp.get("now") or "2026-12-03T00:10:00Z")
    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    global CLIENT_TABLES
    original_tables = CLIENT_TABLES
    CLIENT_TABLES = ROOT / "testing/fixtures/client-build/read"
    reset_vendor_cache()
    try:
        with tempfile.TemporaryDirectory(prefix="ah-contract-replay-") as tmp:
            db = build_fixture(load_fixture(), Path(tmp) / "replay.db")
            snap = read(cfg, db_path=db, now=moment,
                        item_ids=exp.get("item_ids") or [1000, 1001, 1002, 1003])
    except ah_settings.Refusal as exc:
        print(f"replay: read refused {exc.code}: {exc.detail}", file=sys.stderr)
        return 1
    finally:
        CLIENT_TABLES = original_tables
        reset_vendor_cache()
    problems = []
    got = dict(snap.data)
    got["known"] = dict(snap.known)
    for key, sub in want.items():
        if key == "items":
            by_id = {row["item_id"]: row for row in got.get("items") or []}
            for row in sub:
                problems.extend(_subset_problems(by_id.get(row["item_id"]), row,
                                                 f"items[{row['item_id']}]"))
        else:
            problems.extend(_subset_problems(got.get(key), sub, key))
    # build is provenance (this checkout's short HEAD), not a hand-derived
    # value: it must be present and non-empty, and its exact sha is never pinned.
    header = got.get("header") or {}
    if not header.get("build") or header.get("build") == "unknown":
        problems.append("header.build: missing or unknown in a git checkout")
    if problems:
        print("replay: hand-derived expectation not reproduced:", file=sys.stderr)
        for problem in problems[:10]:
            print(f"  {problem}", file=sys.stderr)
        return 1
    cases = sum(1 for _ in want) + len(want.get("items") or [])
    print(f"replay: PASS {cases} hand-derived case(s) over {got['market']['listings']} listing(s)")
    return 0


def check_bindings():
    """Prove each `varies: True` read actually moves the answer, at its field.

    A sentinel is applied to one read at a time and the delta must land on
    exactly the field that read owns. A read frozen to a constant — the
    failure a green self-test cannot see — leaves the delta empty and this
    probe red. Returns 1 naming every read that did not move.
    """
    doc = load_fixture()
    moment = parse_now("2026-12-03T00:10:00Z")
    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    probes = []

    def probe(name, fn):
        try:
            probes.append((name, bool(fn()), ""))
        except Exception as exc:  # noqa: BLE001 - the failure is the finding
            probes.append((name, False, f"{type(exc).__name__}: {exc}"))

    with tempfile.TemporaryDirectory(prefix="ah-contract-bindings-") as tmp:
        tmp = Path(tmp)
        base_db = build_fixture(doc, tmp / "base.db")
        sentinel_doc = json.loads(json.dumps(doc))
        for row in sentinel_doc["listings"]:
            if row[0] == 1002:
                row[1] = 6000  # the single-listing book: 5000 -> 6000
        sentinel_db = build_fixture(sentinel_doc, tmp / "sentinel.db")

        def cache_db_moves():
            a = read(cfg, db_path=base_db, now=moment, item_ids=[1002])["items"][0]
            b = read(cfg, db_path=sentinel_db, now=moment, item_ids=[1002])["items"][0]
            return (a["min_unit"], a["max_unit"], a["market_unit"]) == (5000, 5000, 5000) \
                and (b["min_unit"], b["max_unit"], b["market_unit"]) == (6000, 6000, 6000)

        def scope_moves():
            wider = ah_settings.resolve(
                settings_path=ah_settings.CANARY_SETTINGS,
                cli={"market.house": 999}, env={})
            try:
                read(wider, db_path=base_db, now=moment)
            except ah_settings.Refusal as exc:
                return exc.code == "market_mismatch"
            return False

        def now_moves():
            later = parse_now("2026-12-03T01:10:00Z")
            return read(cfg, db_path=base_db, now=moment)["freshness"]["age_seconds"] == 600 \
                and read(cfg, db_path=base_db, now=later)["freshness"]["age_seconds"] == 4200

        def max_age_moves():
            return read(cfg, db_path=base_db, now=moment)["freshness"]["max_age_seconds"] == 10800 \
                and read(cfg, db_path=base_db, now=moment,
                         max_age_minutes=181)["freshness"]["max_age_seconds"] == 10860

        def item_filter_moves():
            a = read(cfg, db_path=base_db, now=moment, item_ids=[1000])["items"]
            b = read(cfg, db_path=base_db, now=moment, item_ids=[1001])["items"]
            return [r["item_id"] for r in a] == [1000] and [r["item_id"] for r in b] == [1001]

        def client_tables_moves():
            global CLIENT_TABLES
            original = CLIENT_TABLES
            try:
                CLIENT_TABLES = ROOT / "testing/fixtures/client-build/read"
                reset_vendor_cache()
                with_tables = vendor_block(2589)
                empty = tmp / "no-client-tables"
                empty.mkdir(exist_ok=True)
                CLIENT_TABLES = empty
                reset_vendor_cache()
                without_tables = vendor_block(2589)
            finally:
                CLIENT_TABLES = original
                reset_vendor_cache()
            return (with_tables or {}).get("sell_copper") == 13 and without_tables is None

        for name, fn in (("cache_db", cache_db_moves), ("scope", scope_moves),
                         ("now", now_moves), ("max_age_minutes", max_age_moves),
                         ("item_filter", item_filter_moves),
                         ("client_tables", client_tables_moves)):
            probe(name, fn)

    failed = [(name, detail) for name, ok, detail in probes if not ok]
    for name, ok, detail in probes:
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f" ({detail})" if detail and not ok else ""))
    if failed:
        print(f"check-bindings: FAIL {len(failed)} varying read(s) did not move the answer: "
              f"{[name for name, _ in failed]}")
        return 1
    print(f"check-bindings: PASS {len(probes)} varying read(s) reach the answer")
    return 0


def plan():
    return {"schema": SCHEMA, "bindings": BINDINGS,
            "steps": ["connect", "check_cache_schema", "_cache_meta", "_source_counts",
                      "_player_professions", "staleness", "items/vendor", "header",
                      "check_writes"]}


# ------------------------------------------------------------------ self-test
def _refusal(code, fn):
    try:
        fn()
    except ah_settings.Refusal as exc:
        return exc.code == code
    except Exception:  # noqa: BLE001 - any other error is the failure under test
        return False
    return False


def self_test():
    failures = []
    total = 0

    def check(label, condition, detail=""):
        nonlocal total
        total += 1
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    def snapshot(db, cfg=None, **kwargs):
        scope = cfg or ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
        return read(scope, db_path=db, **kwargs)

    doc = load_fixture()
    moment = parse_now("2026-12-03T00:10:00Z")  # fixture stamp is 2026-12-03T00:00:00Z

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        # Vendor facts need a client table, and a checkout does not carry one
        # (ATTRIBUTION.md: the export lives on the machine with the install).
        # The committed fixture build stands in, so this self-test proves the
        # property on any machine instead of passing only where a game client
        # happens to be installed.
        global CLIENT_TABLES
        install_tables = CLIENT_TABLES
        CLIENT_TABLES = ROOT / "testing/fixtures/client-build/read"
        reset_vendor_cache()

        def build(mutate=None, name="canary.db"):
            payload = json.loads(json.dumps(doc))
            if mutate:
                mutate(payload)
            return build_fixture(payload, tmp / name)

        good = build()
        snap = snapshot(good, now=moment)
        check("canary fixture reads without refusal", snap["schema"] == SCHEMA)
        check("market key comes from the cache meta",
              snap["scope"]["market_key"] == "us:horde:2:113", snap["scope"]["market_key"])
        check("freshness is measured from the oldest source",
              snap["freshness"]["age_seconds"] == 600
              and snap["freshness"]["oldest_source"] == "houses",
              f"{snap['freshness']['age_seconds']}s {snap['freshness']['oldest_source']}")
        check("freshness records the bound", snap["freshness"]["max_age_seconds"] == 10800)
        check("houses provenance carries stamp and url",
              snap["sources"]["houses"]["retrieved_at"] == "20261203T000000Z"
              and snap["sources"]["houses"]["url"].endswith("/ruleset/2/auctions/113"),
              json.dumps(snap["sources"]["houses"], sort_keys=True))
        check("commodities provenance is its own block",
              snap["sources"]["commodities"]["url"].endswith("/113/commodities"))
        check("professions provenance names the player",
              snap["sources"]["professions"]["character"] == "canary-player")
        check("per-source depth is reported",
              (snap["sources"]["houses"]["listings"], snap["sources"]["houses"]["units"],
               snap["sources"]["commodities"]["listings"],
               snap["sources"]["commodities"]["units"]) == (8, 8, 6, 38),
              json.dumps({k: (snap["sources"][k]["listings"], snap["sources"][k]["units"])
                          for k in ("houses", "commodities")}))
        check("market depth totals every source",
              (snap["market"]["listings"], snap["market"]["units"], snap["market"]["items"])
              == (14, 46, 4), json.dumps(snap["market"]))
        check("known recipes come from the player row",
              snap.known == {"canary flask": 100, "canary potion": 101}, str(snap.known))
        check("profession summary is sorted and labelled",
              [p["name"] for p in snap["sources"]["professions"]["professions"]]
              == ["Alchemy", "Tailoring"],
              str(snap["sources"]["professions"]["professions"]))

        priced = snapshot(good, now=moment, with_offers=True, include_items=True)
        check("offers merge both sources per item",
              priced.offers[1000] == [(300, 1, "h"), (400, 1, "h"), (500, 9, "c"),
                                      (600, 9, "c")], str(priced.offers.get(1000)))
        item = {block["item_id"]: block for block in priced["items"]}
        check("item depth: units, listings, min and max",
              (item[1000]["units"], item[1000]["listings"], item[1000]["min_unit"],
               item[1000]["max_unit"]) == (20, 4, 300, 600), str(item[1000]))
        check("item market unit price is the cheapest 15% of units, not the floor",
              item[1000]["market_unit"] == 400, str(item[1000]["market_unit"]))
        check("a thin book prices at its only listing", item[1002]["market_unit"] == 5000)
        check("depth fill stops at the book",
              cost_for(priced.offers[1000], 11) == 300 + 400 + 500 * 9)
        check("depth fill refuses past the book", cost_for(priced.offers[1000], 21) is None)
        asked = snapshot(good, now=moment, item_ids=[9999])
        check("a missing item is an empty depth block, not an error",
              asked["items"][0]["listings"] == 0
              and asked["items"][0]["market_unit"] is None, str(asked["items"]))

        # vendor facts come through the client's documented CLI -----------
        check("the document names the client table build it read",
              priced["client_table"]["ok"] is True
              # the fixture's newest window; 71140 is 71139 with one SellPrice moved
              and priced["client_table"]["build"] == "1.60.1.71140"
              and priced["client_table"]["rows"] >= 3,
              str(priced["client_table"]))
        nameless = snapshot(good, now=moment, item_ids=[999999999])
        check("an id the client cannot name carries no vendor block",
              "vendor" not in nameless["items"][0], str(nameless["items"][0]))

        # Single-id questions in one process used to answer only the id that
        # triggered the lazy load, and every later id missed for the run.
        reset_vendor_cache()
        series = {item_id: vendor_block(item_id)
                  for item_id in (258882, 19019, 2589, 999999999)}
        check("three ids asked one at a time each get their own vendor block",
              (series[258882] or {}).get("sell_copper") == 21  # the moved row, 71139 says 20
              and (series[19019] or {}).get("quality") == 5
              and (series[2589] or {}).get("sell_copper") == 13,
              json.dumps(series))
        check("an id the table does not hold stays absent, and the series continues",
              series[999999999] is None and vendor_block(2589) is not None,
              json.dumps(series))

        original_resolve = client_table_cli.resolve
        dispatched = []

        def counting(ids, **kwargs):
            dispatched.append(sorted(ids))
            return original_resolve(ids, **kwargs)

        client_table_cli.resolve = counting
        try:
            reset_vendor_cache()
            vendor_block(999999999)
            vendor_block(999999999)
            vendor_block(258882)
            vendor_block(19019)
        finally:
            client_table_cli.resolve = original_resolve
        check("a miss is asked once, then remembered: three new ids, three calls",
              len(dispatched) == 3, str(dispatched))

        original_tables = CLIENT_TABLES
        empty_tables = tmp / "no-client-tables"
        empty_tables.mkdir()
        CLIENT_TABLES = empty_tables
        reset_vendor_cache()
        try:
            blind = snapshot(good, now=moment, item_ids=[1000])
        finally:
            CLIENT_TABLES = original_tables
            reset_vendor_cache()
        check("a host without the client table loses the column, never the plan",
              blind["client_table"]["ok"] is False
              and blind["client_table"]["refused"] == "client_table_unavailable"
              and blind["items"][0]["item_id"] == 1000
              and "vendor" not in blind["items"][0],
              str(blind["client_table"]))

        again = snapshot(good, now=moment, with_offers=True, include_items=True)
        CLIENT_TABLES = install_tables
        reset_vendor_cache()

        check("same cache and --now is byte-identical", priced.as_json() == again.as_json())
        check("json output keeps integer copper",
              '"market_unit": 400' in again.as_json())
        check("header names source, build and both stamps",
              priced["header"]["source"] == SCRIPT_REL
              and bool(priced["header"]["build"]) and priced["header"]["build"] != "unknown"
              and priced["header"]["generated_at"] == "2026-12-03T00:10:00Z"
              and priced["header"]["content_checked_at"] == "2026-12-03T00:00:00Z",
              json.dumps(priced["header"]))
        check("snapshot fields match the declared BINDINGS writes",
              check_writes(priced.data) == [],
              "; ".join(check_writes(priced.data)))
        drifted = json.loads(json.dumps(priced.data))
        del drifted["freshness"]["now"]
        check("a planted field-drop is named by check_writes",
              any("freshness" in p for p in check_writes(drifted)),
              str(check_writes(drifted)))
        # The reason channel is metadata, not a field: a nulled value carries a
        # `nulls` entry beside it (absent.null) and that must not read as drift,
        # while a real extra field must still be named. Planted through
        # absent.null itself, so the shape under test is the writer's own.
        nulled = json.loads(json.dumps(priced.data))
        absent.null(nulled["sources"]["professions"], "known_recipes", "no_data")
        check("the nulls reason channel is not a drifted field",
              check_writes(nulled) == [], "; ".join(check_writes(nulled)))
        renamed = json.loads(json.dumps(priced.data))
        renamed["sources"]["professions"]["bogus"] = 1
        check("a real extra field on a source is still named",
              any("professions" in p for p in check_writes(renamed)),
              str(check_writes(renamed)))

        # negative controls -------------------------------------------------
        def stale(payload):
            for key in ("retrieved_at", "houses_retrieved_at",
                        "commodities_retrieved_at", "professions_retrieved_at"):
                payload["meta"][key] = "20200101T000000Z"

        check("stale snapshot refuses stale_snapshot",
              _refusal("stale_snapshot",
                       lambda: snapshot(build(stale, "stale.db"), now=moment)))
        check("one stale source is enough to refuse",
              _refusal("stale_snapshot", lambda: snapshot(
                  build(lambda p: p["meta"].__setitem__(
                      "commodities_retrieved_at", "20261202T000000Z"), "one-stale.db"),
                  now=moment)))

        check("foreign market refuses market_mismatch",
              _refusal("market_mismatch", lambda: snapshot(
                  build(lambda p: p["meta"].__setitem__("market_key", "us:horde:2:999"),
                        "foreign.db"), now=moment)))
        check("cache without listings refuses missing_snapshot",
              _refusal("missing_snapshot", lambda: snapshot(
                  build(lambda p: p.__setitem__("listings", []), "empty.db"), now=moment)))
        check("absent cache file refuses missing_snapshot",
              _refusal("missing_snapshot",
                       lambda: snapshot(tmp / "never-written.db", now=moment)))
        check("cache without retrieved_at refuses refused_schema",
              _refusal("refused_schema", lambda: snapshot(
                  build(lambda p: p["meta"].pop("retrieved_at"), "no-stamp.db"),
                  now=moment)))
        check("cache without a source url refuses refused_schema",
              _refusal("refused_schema", lambda: snapshot(
                  build(lambda p: p["meta"].pop("commodities_url"), "no-url.db"),
                  now=moment)))
        def unparseable(payload):
            for key in ("retrieved_at", "houses_retrieved_at",
                        "commodities_retrieved_at", "professions_retrieved_at"):
                payload["meta"][key] = "yesterday"

        check("unparseable stamp refuses refused_schema",
              _refusal("refused_schema",
                       lambda: snapshot(build(unparseable, "bad-stamp.db"), now=moment)))

        old_schema = tmp / "old-schema.db"
        con = sqlite3.connect(str(old_schema))
        con.execute("CREATE TABLE ah_listings (item_id INTEGER, unit_price INTEGER, "
                    "source TEXT)")
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        con.commit()
        con.close()
        check("cache without a qty column refuses refused_schema",
              _refusal("refused_schema", lambda: snapshot(old_schema, now=moment)))
        check("cache without the player row refuses no_player_snapshot",
              _refusal("no_player_snapshot", lambda: snapshot(
                  build(lambda p: p.__setitem__("players", {}), "no-player.db"),
                  now=moment)))
        check("profession payload without lists refuses refused_schema",
              _refusal("refused_schema", lambda: snapshot(
                  build(lambda p: p["players"]["canary-player"].__setitem__(
                      "payload", {"primaries": "nope"}), "bad-payload.db"), now=moment)))
        check("another player's snapshot is not used for this one",
              _refusal("no_player_snapshot", lambda: snapshot(
                  build(lambda p: p["players"].__setitem__(
                      "another-player", p["players"].pop("canary-player")),
                        "other-player.db"), now=moment)))

        wider = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                    cli={"market.house": 111}, env={})
        check("a second market does not read the canary cache",
              _refusal("market_mismatch", lambda: snapshot(good, cfg=wider, now=moment)))
        check("a tighter freshness bound turns a fresh cache stale",
              _refusal("stale_snapshot",
                       lambda: snapshot(good, now=moment, max_age_minutes=5)))
        check("a looser bound accepts an older cache",
              snapshot(good, now=parse_now("2030-01-01T00:00:00Z"),
                       max_age_minutes=10 ** 9)["freshness"]["age_seconds"] > 0)
        check("a bad freshness bound is a named refusal",
              _refusal("bad_max_age", lambda: resolve_max_age("soon")))
        check("a bad --now is a named refusal",
              _refusal("bad_now", lambda: parse_now("yesterday")))

        # one-source gate -----------------------------------------------
        check("live tree reads prices only through this reader",
              scan_one_source() == [], str(scan_one_source()[:3]))
        planted = tmp / "planted"
        planted.mkdir()
        (planted / "direct_sql.py").write_text(
            "def leak(con):\n    return con.execute('SELECT * FROM ah_listings')\n",
            encoding="utf-8", newline="")
        (planted / "tsm_reader.py").write_text(
            "import tsm_prices\nrows = tsm_prices.load_rows(False)\n",
            encoding="utf-8", newline="")
        (planted / "archive_reader.py").write_text(
            "import glob\nfiles = glob.glob('*_houses.json')\n",
            encoding="utf-8", newline="")
        rules = {finding["rule"] for finding in scan_one_source(planted)}
        check("planted ah_listings SQL is flagged", "ah_listings" in rules)
        check("planted tsm_prices import is flagged", "tsm_prices" in rules)
        check("planted dated-archive reader is flagged", "dated archive" in rules)

        # formula-mutation probes: corrupt the pricing formula, not the
        # input. Replay can lock a systematically wrong formula in
        # byte-perfectly, so each probe copies this module's source to a
        # temp dir, mutates the production helper's text, imports the copy
        # under a distinct name (the original scripts dir stays on sys.path
        # so sibling imports resolve), and requires both the hand-derived
        # value and the replay comparison against
        # testing/fixtures/auction-readers/ah-contract-expected.json to
        # refuse the mutated answer by name. The real module file is never
        # written; the temp dir is removed on exit.
        def mutation_probe(anchor, insert_line, item_id, field, expected,
                           mutated_want):
            try:
                source = Path(__file__).read_text(encoding="utf-8")
                if source.count(anchor) != 1:
                    return False, (f"mutation anchor {anchor!r} occurs "
                                   f"{source.count(anchor)}x, want 1x")
                mutated_source = source.replace(anchor, anchor + insert_line, 1)
                with tempfile.TemporaryDirectory(
                        prefix="ah-contract-mutation-") as mut_tmp:
                    # Keep the copy at the depth this module has in the tree.
                    # A copy straight into the temp root is three levels from
                    # `/` (the runner's TMPDIR is /tmp), so `parents[3]` at
                    # import dies IndexError there while a deep local TMPDIR
                    # hides it; the probe's own repointing of ROOT comes after
                    # the import, so the depth is what has to hold.
                    mut_path = (Path(mut_tmp) / "wow-auction" / "router"
                                / "scripts" / "ah_contract_mutated.py")
                    mut_path.parent.mkdir(parents=True, exist_ok=True)
                    if len(mut_path.resolve().parents) < 4:
                        return False, (f"mutation copy {mut_path} is too shallow "
                                       "for the module's parents[3] root lookup")
                    mut_path.write_text(mutated_source, encoding="utf-8",
                                        newline="")
                    scripts_dir = str(Path(__file__).resolve().parent)
                    if scripts_dir not in sys.path:
                        sys.path.insert(0, scripts_dir)
                    name = f"ah_contract_mut_{item_id}_{field}"
                    spec = importlib.util.spec_from_file_location(name, mut_path)
                    if spec is None or spec.loader is None:
                        return False, f"cannot load mutated copy {mut_path}"
                    mod = importlib.util.module_from_spec(spec)
                    sys.modules[name] = mod
                    spec.loader.exec_module(mod)
                    # The copy sits outside the repo, so its repo-relative
                    # globals point at the temp dir; repoint them at this
                    # checkout before any read or replay on the copy.
                    setattr(mod, "ROOT", ROOT)
                    setattr(mod, "FIXTURE", FIXTURE)
                    setattr(mod, "CLIENT_TABLES", CLIENT_TABLES)
                    mod.reset_vendor_cache()
                    cfg = ah_settings.resolve(
                        settings_path=ah_settings.CANARY_SETTINGS, env={})
                    row = mod.read(cfg, db_path=good, now=moment,
                                   item_ids=[item_id])["items"][0]
                    mutated_value = row[field]
                    replay_out = io.StringIO()
                    with contextlib.redirect_stderr(replay_out), \
                            contextlib.redirect_stdout(replay_out):
                        replay_rc = mod.replay(
                            ROOT / "testing/fixtures/auction-readers/"
                                   "ah-contract-expected.json")
                    mod.reset_vendor_cache()
                    refused_by_name = (
                        replay_rc != 0
                        and f"items[{item_id}]" in replay_out.getvalue()
                        and field in replay_out.getvalue())
                    ok = (mutated_value == mutated_want
                          and mutated_value != expected
                          and refused_by_name)
                    detail = (
                        f"mutated {field}={mutated_value!r} "
                        f"(want {mutated_want!r}, hand-derived {expected!r}); "
                        f"replay rc={replay_rc} "
                        f"refused_by_name={refused_by_name}; replay: "
                        + " | ".join(replay_out.getvalue().splitlines()[:3]))
                    return ok, detail
            except Exception as exc:  # noqa: BLE001 - the failure is the finding
                return False, f"{type(exc).__name__}: {exc}"

        # Anchors are split literals: written whole, the probe's own source
        # would be a second occurrence of the anchor it searches for.
        ok, detail = mutation_probe(
            "def market_unit(offers, share=" + "DEPTH_SHARE):",
            "\n    return int(offers[0][0]) if offers else None"
            "  # MUTATION-PROBE market_unit->min",
            1000, "market_unit", 400, 300)
        check("formula-mutation probe: market_unit->min (item 1000 "
              "market_unit 300 != hand-derived 400, replay refuses by name)",
              ok, detail)
        ok, detail = mutation_probe(
            "def median_" + "int(values):",
            "\n    return int(min(values)) if values else None"
            "  # MUTATION-PROBE median_int->min",
            1003, "median_unit", 500000, 5000)
        check("formula-mutation probe: median_unit->min (item 1003 "
              "median_unit 5000 != hand-derived 500000, replay refuses "
              "by name)", ok, detail)

    # live cache: only when the gitignored DB tree is bootstrapped locally
    try:
        live_db = ah_settings.ah_db()
    except ah_settings.Refusal:
        live_db = None
        print("  skip live cache (no DB namespace in this checkout)")
    if live_db is not None and live_db.is_file():
        live_cfg = ah_settings.resolve(env={})
        try:
            live = read(live_cfg, max_age_minutes=10 ** 9)
            check("live cache reads for the committed scope",
                  live["market"]["listings"] > 0
                  and live["sources"]["professions"]["known_recipes"] > 0,
                  json.dumps(live["market"]))
            check("live cache freshness is reported",
                  live["freshness"]["retrieved_at"] != ""
                  and live["freshness"]["age_seconds"] >= 0)
        except ah_settings.Refusal as exc:
            check("live cache reads for the committed scope", False,
                  f"refused {exc.code}: {exc.detail}")

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print(f"self-test: {total - len(failures)}/{total} checks passed, "
          "planted defects refused by name")
    return 0


# ------------------------------------------------------------------------ CLI
def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(__doc__ or "ah_contract").splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ah_settings.add_arguments(parser)
    parser.add_argument("--db", metavar="PATH",
                        help="AH cache to read (default: db_paths.AH_DB)")
    parser.add_argument("--max-age-minutes", type=float, metavar="MIN",
                        help="refuse stale_snapshot past this age "
                             f"(default $WOW_AUCTION_MAX_AGE_MIN or {DEFAULT_MAX_AGE_MIN})")
    parser.add_argument("--item", type=int, action="append", metavar="ID",
                        help="include this item's depth block (repeatable)")
    parser.add_argument("--items", action="store_true",
                        help="include a depth block for every item in the cache")
    parser.add_argument("--now", metavar="ISO8601",
                        help="evaluate freshness at this UTC instant (replay/tests)")
    parser.add_argument("--fixture-db", metavar="PATH",
                        help="materialise the committed canary fixture at PATH and exit")
    parser.add_argument("--self-test", action="store_true",
                        help="run the reader self-test, negative controls and one-source gate")
    parser.add_argument("--replay", metavar="PATH",
                        help="compare the committed canary against a hand-derived expectation")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove every varying BINDINGS read reaches the answer")
    parser.add_argument("--header", action="store_true",
                        help="print only the provenance header as JSON")
    parser.add_argument("--deopt", action="store_true",
                        help="print the run plan and BINDINGS as JSON")
    args = parser.parse_args(argv)
    if args.header:
        print(json.dumps({"header": standalone_header()}, indent=2, sort_keys=True))
        return 0
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.deopt:
        print(json.dumps(plan(), indent=2, sort_keys=True))
        return 0
    if args.fixture_db:
        print(f"wrote fixture cache {build_fixture(load_fixture(), args.fixture_db)}")
        return 0
    try:
        cfg = ah_settings.resolve_from_args(args)
        if args.scope:
            sys.stdout.write(ah_settings.scope_json(cfg))
            return 0
        snap = read(cfg, db_path=args.db, now=args.now,
                    max_age_minutes=args.max_age_minutes,
                    include_items=args.items, item_ids=args.item)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail},
                         indent=2, sort_keys=True))
        return 3
    except Exception as exc:  # noqa: BLE001 - cron needs a non-zero exit, not a traceback
        print(f"ah_contract failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(snap.as_json())
    return 0


if __name__ == "__main__":
    sys.exit(main())
