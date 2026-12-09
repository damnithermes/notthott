#!/usr/bin/env python3
"""No-agent watcher for large vendor-buy / AH-sell flips for the configured player.

Reads the current-state SQLite AH cache (Blizzard Forever auction API), vendor
buy prices (client ItemSparse `BuyPrice`, projected into the KB — no TSM, no
addon), and the KB vendor-source table. Prints an executive brief only
for new large wins. Scope (market label, cut, player) comes from ah_settings.py;
nothing here names a player, house or cut.

Usage:
  python3 wow_vendor_watch.py --force          # the brief, without alert state
  python3 wow_vendor_watch.py --json           # the watch document on stdout
  python3 wow_vendor_watch.py --json --vendor-json PATH
  python3 wow_vendor_watch.py --self-test
  python3 wow_vendor_watch.py --replay testing/fixtures/vendor-watch/expected.json
  python3 wow_vendor_watch.py --check-bindings
  python3 wow_vendor_watch.py --header

`--json` prints `wow-auction-vendor-watch/1` and writes nothing: no report, no
log, no alert state. It is the mode the site dispatches, because a request must
leave the host unchanged. `--vendor-json` (or `$WOW_AUCTION_VENDOR_JSON`) names
vendor prices as `{"schema": ..., "source": ..., "observed_at": ...,
"items": {"<item id>": <copper>}}`; without it the vendor price is the client's
own number — ItemSparse `BuyPrice` through the KB's `items.buy_price_copper` —
and only a KB built before that column existed falls through to the in-repo
`tsm_vendor.py` reader. An undated price file refuses
`vendor_undated`: a price with no age is not a price. Refusals are
`{"ok": false, "refused": ...}` with exit 3. The brief mode's executive
formatting still comes from the HUD skill scripts, lazy-imported there only.
"""
import argparse
import copy
import json
import os
import sqlite3
import statistics
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ah_contract
import ah_money
import ah_settings
import tsm_vendor


def _brief_helpers():
    """(clip, render_brief, atomic_write, read_json, select_alerts) for brief mode.

    Lazy by design: the site's `--json` path must answer from a clean clone
    with no HUD skill scripts on its path, so the executive-brief helpers are
    imported only when a brief is actually rendered. A missing helper refuses
    `missing_dependency` by name, never a traceback.
    """
    for extra in (str(ah_settings.tools_dir()), str(Path.home() / ".hermes/scripts")):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    try:
        from brief_format import clip, render_brief  # noqa: E402
        from wow_craft_watch import atomic_write, read_json, select_alerts  # noqa: E402
    except ImportError as exc:
        raise ah_settings.Refusal(
            'missing_dependency',
            f'vendor brief needs the HUD skill scripts (brief_format, '
            f'wow_craft_watch): {exc}')
    return clip, render_brief, atomic_write, read_json, select_alerts

STATE = Path(os.environ.get("WOW_AUCTION_STATE") or Path.home() / ".hermes/scripts/state")
REPORT = STATE / 'wow-vendor-watch.json'
ALERTS = STATE / 'wow-vendor-watch-alerts.json'
LOG = STATE / 'wow-vendor-watch.log'
MIN_NET = 5 * 10000    # 5g
MIN_RATIO = 2.0
# The AH snapshot is refreshed hourly (`0 * * * *`, job 36842666d39d), so a
# bound shorter than one cycle refuses for part of every hour by construction:
# 25 minutes was dead 35 minutes an hour. One cycle plus slack is the strictest
# bound the refresh contract can honour, and it is still half the site's own
# 180-minute ah-cache bound. Raise it deliberately, never to make a red gate green.
MAX_CACHE_AGE_MIN = 70
SCHEMA = 'wow-auction-vendor-watch/1'

# The reads and writes of the answer. `scope_settings` is a request read: the
# market cut from ah_settings MUST move `net`, or every caller sees one scope's
# flips. `vendor_prices`, `ah_offers` and `vendor_sources` are source reads:
# each decides which rows exist and what they quote. `limits` is the applied
# floor. check_writes() fails when a row's fields drift from this table.
BINDINGS = {
    'reads': {
        'vendor_prices': {'kind': 'source', 'varies': True,
                          'why': 'vendor copper per item id (client ItemSparse '
                                 'BuyPrice via the KB, TSM SavedVariables or a '
                                 'dated --vendor-json file) decides each row\'s '
                                 'vendor price, net and ratio'},
        'ah_offers': {'kind': 'source', 'varies': True,
                      'why': 'AH cache offers per item decide ah_min, median '
                             'and listing count for every flip row'},
        'vendor_sources': {'kind': 'source', 'varies': True,
                           'why': 'KB item_sources kind=vendor rows decide '
                                  'which items are vendor-sourced and name '
                                  'the vendor and zone'},
        'vendor_stocks': {'kind': 'source', 'varies': True,
                          'why': 'KB npc_vendor table provides maxcount and incrtime '
                                 'for vendor-source items'},
        'scope_settings': {'kind': 'request', 'varies': True,
                           'why': 'the market cut and market_key from '
                                  'ah_settings scope scale net; a different '
                                  'cut moves every flip row'},
        'limits': {'kind': 'request', 'varies': True,
                   'why': '--min-net/--min-ratio floor decides which rows '
                          'appear in the document'},
    },
    'writes': {
        'document': ['schema', 'ok', 'rows', 'demoted', 'demote_counts',
                     'freshness', 'market', 'scope',
                     'cut', 'market_key', 'vendor', 'limits', 'sources'],
        'rows': ['itemID', 'name', 'vendor', 'vendorText', 'ah_min',
                 'ahMinText', 'ah_median', 'ahMedianText', 'net_at_market',
                 'net_at_marketText', 'ratio_at_market', 'book_source',
                 'cheapest_ask', 'units_at_cheapest', 'median', 'total_listings',
                 'total_units', 'vendor_name', 'zone', 'extra', 'vendor_stock'],
        'vendor': ['source', 'age', 'observed_at'],
        'limits': ['min_net', 'min_ratio', 'max_age_minutes'],
    },
}

ROW_FIELDS = tuple(BINDINGS['writes']['rows'])
DOCUMENT_FIELDS = tuple(BINDINGS['writes']['document'])
VENDOR_FIELDS = tuple(BINDINGS['writes']['vendor'])
LIMITS_FIELDS = tuple(BINDINGS['writes']['limits'])


def check_writes(rows, document=None):
    """Fail when a row (or the document around it) drifts from BINDINGS."""
    for row in rows:
        if tuple(row.keys()) != ROW_FIELDS:
            raise ValueError(f'vendor row fields drifted from BINDINGS: {sorted(row)}')
    if document is not None:
        if tuple(document.keys()) != DOCUMENT_FIELDS:
            raise ValueError(
                f'vendor document fields drifted from BINDINGS: {sorted(document)}')
        if tuple(document['vendor'].keys()) != VENDOR_FIELDS:
            raise ValueError('vendor provenance fields drifted from BINDINGS: '
                             f"{sorted(document['vendor'])}")
        if tuple(document['limits'].keys()) != LIMITS_FIELDS:
            raise ValueError('limits fields drifted from BINDINGS: '
                             f"{sorted(document['limits'])}")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def log(line):
    STATE.mkdir(parents=True, exist_ok=True)
    with LOG.open('a', encoding='utf-8') as handle:
        handle.write(line + '\n')


def age_text(stamp, now=None):
    """Age of a price stamp; `now` lets a replay pin it (never the page's clock)."""
    moment = now or datetime.now(timezone.utc)
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment.replace('Z', '+00:00'))
    seconds = max(0, int((moment - stamp).total_seconds()))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    if days:
        return f'{days}d {hours}h'
    if hours:
        return f'{hours}h {rem // 60}m'
    return f'{rem // 60}m'


def vendor_prices(path=None, now=None, client=None, build=''):
    """(prices, age text, source label, observed stamp), from a file, the client or TSM.

    Precedence, first hit wins:

      1. a dated price file (`--vendor-json` / $WOW_AUCTION_VENDOR_JSON) — the
         gated form, so the site can be proven without a game client;
      2. the client's own numbers: ItemSparse `BuyPrice`, projected into the KB's
         `items.buy_price_copper` at build time (`client` is that map, `build`
         names the table build). This is the whole catalogue of vendor-sold
         items, not a captured handful, and it needs no TSM and no addon;
      3. the TSM SavedVariables, kept as the last resort for a KB built before
         the buy-price column existed.

    Client facts age by build, not wall clock: the client branch names the build
    as its provenance and carries no observed stamp, so the page cannot age a
    table fact with a clock. A file that does not date its prices refuses
    `vendor_undated` rather than letting the page age them with the clock.
    """
    if path:
        file = Path(path)
        try:
            doc = json.loads(file.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise ah_settings.Refusal(
                'vendor_unreadable', f'vendor price file {file.name}: {exc}')
        items = doc.get('items') if isinstance(doc, dict) else None
        if not isinstance(items, dict) or not items:
            raise ah_settings.Refusal(
                'tsm_empty', f'vendor price file {file.name} holds no items')
        observed = doc.get('observed_at')
        if not observed:
            raise ah_settings.Refusal(
                'vendor_undated',
                f'vendor price file {file.name} carries no observed_at; '
                'an undated price is not a price')
        try:
            stamp = datetime.fromisoformat(str(observed).replace('Z', '+00:00'))
        except ValueError:
            raise ah_settings.Refusal(
                'vendor_undated',
                f'observed_at {observed!r} in {file.name} is not an ISO timestamp')
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        out = {}
        for key, value in items.items():
            price = int(float(value))
            if price > 0:
                out[int(key)] = price
        return (out, age_text(stamp, now), str(doc.get('source') or 'a vendor price file'),
                str(observed))
    if client:
        label = f'client ItemSparse, build {build}' if build else 'client ItemSparse'
        return (dict(client), '', label, '')
    prices, stamp = tsm_vendor.read_vendor_prices()
    return (prices, age_text(stamp, now), 'TSM SavedVariables',
            stamp.isoformat(timespec='seconds'))


def vendor_sources(kb):
    """(item names, item id -> vendor source rows, item id -> client buy price).

    The third map is the vendor price itself. ItemSparse's `BuyPrice` is what a
    vendor charges, it is projected into the KB's `items.buy_price_copper` at
    build time, and it covers every vendor-sold item the build knows (1,749 of
    the 1,751 vendor-source ids in build 1.60.1.71139) rather than only the
    merchants a captured addon or TSM session happened to open. Client facts age
    by build, not wall clock, so it carries no observed stamp.
    """
    con = sqlite3.connect(f'file:{kb}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        names = {r['id']: r['name'] for r in con.execute('SELECT id,name FROM items')}
        sources = {}
        for row in con.execute(
                "SELECT item_id,name,zone,extra FROM item_sources WHERE kind='vendor'"):
            sources.setdefault(row['item_id'], []).append(
                {'name': row['name'], 'zone': row['zone'], 'extra': row['extra']})
        prices = {}
        try:
            for row in con.execute(
                    "SELECT i.id AS id, i.buy_price_copper AS buy FROM items i "
                    "WHERE i.buy_price_copper > 0 AND i.id IN "
                    "(SELECT item_id FROM item_sources WHERE kind='vendor')"):
                prices[row['id']] = row['buy']
        except sqlite3.Error:
            # A KB built before the buy-price column existed answers no client
            # price; the caller falls through to its next source by name.
            prices = {}
        try:
            meta = dict(con.execute('SELECT key,value FROM meta').fetchall())
        except sqlite3.Error:
            meta = {}
    finally:
        con.close()
    return names, sources, prices, str(meta.get('build') or '')


def _rank_by_depth(offers, vendors, sources, names, cut, min_net, min_ratio,
                   vendor_stocks, house_faction):
    """Rank vendor flips by depth price, demote thin and foreign rows.

    Returns (ranked_rows, demoted_rows, demote_counts).

    - Ranked rows are sorted by net_at_market descending (from depth price).
    - Demoted rows fall into 'thin_depth' (units < 3) or 'foreign_source'
      (vendor not usable by this house's faction, or source outside ranking book).
    - book_source identifies which source (houses/h, commodities/c, professions/p)
      the ranking used for depth pricing.
    """
    from collections import defaultdict

    demoted = []
    demote_counts = defaultdict(int)
    ranked = []

    for item_id, vendor in vendors.items():
        where = sources.get(item_id)
        if not where:
            continue
        listings = offers.get(item_id, [])
        if not listings:
            continue

        # Determine book_source from the listing source codes
        source_codes = set(source for _unit, _qty, source in listings)
        # houses='h', commodities='c', professions='p'
        # For vendor watch, we price against houses book only
        # A foreign_source is when the item's listings are only on commodities/professions
        # or the vendor is not reachable by the house's faction
        if 'h' in source_codes:
            book_source = 'h'
        elif 'c' in source_codes:
            book_source = 'c'
        else:
            book_source = source_codes.pop() if source_codes else ''

        # Check if this is a foreign source for the Alliance house
        foreign_source = False
        reasons = []
        for place in where:
            if place.get('extra'):
                # extra contains the source id; check if it's reachable by this house's faction
                extra = place.get('extra', '')
                # If vendor is not usable by this faction, mark as foreign
                if house_faction == 'Alliance' and 'Horde' in extra:
                    foreign_source = True
                elif house_faction == 'Horde' and 'Alliance' in extra:
                    foreign_source = True

        # Count total units
        total_units = sum(int(qty) for _unit, qty, _source in listings)
        total_listings = len(listings)

        # Determine if this row should be demoted
        if total_units < 3:
            foreign_source = True
            reasons.append('thin_depth')
        if foreign_source:
            reasons.append('foreign_source')
            # Add vendor reachability info
            for place in where:
                if not place.get('zone'):
                    reasons.append('no_Alliance_seller')

        # Build depth block for market_unit calculation
        sorted_listings = sorted(listings, key=lambda x: x[0])  # Sort by unit price
        depth = ah_contract.depth_block(sorted_listings)
        market_unit = depth.get('market_unit')

        if market_unit is None:
            continue

        # Compute net_at_market from depth price
        net_at_market = int(market_unit * (1 - cut)) - vendor
        ratio_at_market = market_unit / vendor if vendor else 0

        # Apply min_net and min_ratio filters to ranked rows only
        if net_at_market < min_net or ratio_at_market < min_ratio:
            if not foreign_source and total_units >= 3:
                # This row would be ranked if it passed the filters
                continue

        place = where[0]  # Deterministic: first place after ordering below
        row = {
            'itemID': item_id, 'name': names.get(item_id, str(item_id)),
            'vendor': vendor, 'vendorText': ah_money.format_copper(vendor),
            'ah_min': min(int(unit) for unit, _qty, _source in listings),
            'ahMinText': ah_money.format_copper(min(int(unit) for unit, _qty, _source in listings)),
            'ah_median': int(statistics.median(int(unit) for unit, _qty, _source in listings)),
            'ahMedianText': ah_money.format_copper(int(statistics.median(int(unit) for unit, _qty, _source in listings))),
            'net_at_market': net_at_market,
            'net_at_marketText': ah_money.format_copper(net_at_market),
            'ratio_at_market': round(ratio_at_market, 2),
            'book_source': book_source,
            'cheapest_ask': int(listings[0][0]) if listings else 0,
            'units_at_cheapest': int(listings[0][1]) if listings else 0,
            'median': int(statistics.median(int(unit) for unit, _qty, _source in listings)),
            'total_listings': total_listings,
            'total_units': total_units,
            'vendor_name': place.get('name'),
            'zone': place.get('zone'),
            'extra': place.get('extra', ''),
            'vendor_stock': vendor_stocks.get((item_id, place.get('name'))),
        }

        if foreign_source:
            demote_counts['foreign_source'] += 1
            if 'thin_depth' in reasons:
                demote_counts['thin_depth'] += 1
            row['demoted'] = True
            row['demote_reasons'] = reasons
            demoted.append(row)
        else:
            ranked.append(row)

    # Sort ranked by net_at_market descending
    ranked.sort(key=lambda r: r['net_at_market'], reverse=True)

    # Demote rows are not sorted
    return ranked, demoted, dict(demote_counts)


def scan_rows(offers, vendors, sources, names, cut, min_net, min_ratio):
    """The same filter the brief uses, split out so the JSON mode shares it."""
    # Legacy implementation kept for backwards compatibility during migration
    # This now calls the new rank_by_depth with defaults
    return _rank_by_depth(offers, vendors, sources, names, cut, min_net, min_ratio,
                          vendor_stocks={}, house_faction='Alliance')


def vendor_stocks(kb):
    """(vendor, item_id) -> (maxcount, incrtime) from npc_vendor.

    The KB's npc_vendor table carries the vendor's stock info. We key by
    (vendor_name, item_id) to match the item_sources join. Where a (vendor, item)
    pair is absent, the row says "vendor unlocated" rather than guessing stock.

    Returns a map of {(vendor_name, item_id): {'maxcount': int, 'incrtime': int}}.
    Returns empty dict if npc_vendor table does not exist.
    """
    con = sqlite3.connect(f'file:{kb}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        # Check if npc_vendor table exists
        tables = {row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='npc_vendor'")}
        if not tables:
            return {}

        stocks = {}
        for row in con.execute(
                "SELECT npc_name, item_id, maxcount, incrtime FROM npc_vendor"):
            key = (row['npc_name'], int(row['item_id']))
            stocks[key] = {
                'maxcount': int(row['maxcount']) if row['maxcount'] else None,
                'incrtime': int(row['incrtime']) if row['incrtime'] else None,
            }
    finally:
        con.close()
    return stocks


def build_document(cfg, snap, vendor_file, min_net, min_ratio, now=None,
                   kb=None):
    """The watch's own document: rows, the vendor's provenance, and the floor.

    `limits` is the filter as applied, and `absent.check` reads it: a page that
    rendered flips without the net, ratio and age bound would be quoting a
    screen whose threshold it never showed. The three numbers come from the
    arguments and the module's constant — never from a renderer's default.

    Returns (document, demoted_rows, demote_counts) for the full picture.
    """
    cut = cfg['market']['cut']
    names, sources, client_prices, build = vendor_sources(kb or ah_settings.kb_db())
    vendors, vendor_age, vendor_source, vendor_observed = \
        vendor_prices(vendor_file, now=now, client=client_prices, build=build)
    vendor_stocks_map = vendor_stocks(kb or ah_settings.kb_db())
    # Get faction from config; default to Alliance for safety
    house_faction = cfg['market'].get('faction', 'Alliance')
    ranked, demoted, demote_counts = _rank_by_depth(
        snap.offers, vendors, sources, names, cut, min_net, min_ratio,
        vendor_stocks_map, house_faction)
    document = {
        'schema': SCHEMA, 'ok': True,
        'rows': ranked,
        'demoted': demoted,
        'demote_counts': demote_counts,
        'freshness': snap['freshness'],
        'market': snap['market'],
        'scope': snap['scope'],
        'cut': cut, 'market_key': ah_settings.market_key(cfg),
        'vendor': {'source': vendor_source, 'age': vendor_age,
                   'observed_at': vendor_observed},
        'limits': {'min_net': min_net, 'min_ratio': min_ratio,
                   'max_age_minutes': MAX_CACHE_AGE_MIN},
        'sources': snap['sources'],
    }
    check_writes(ranked, document)
    return document, demoted, demote_counts


# --- gates: hermetic proofs over synthetic inputs, no live cache/KB/clock ---
def _fixture_inputs():
    """Hand-built scan inputs shared by --self-test and --check-bindings.

    Copper is written out by hand here; the expected nets in self_test()
    were worked from these numbers as int(ah_min * (1 - cut)) - vendor.

    Note: For demotion tests, see _dwight_fixture_inputs() below.
    """
    return {
        'cut': 0.05,
        'vendors': {4601: 10000, 7067: 3000, 1710: 20000, 9999: 1000,
                    11137: 1000, 2222: 50000},
        'offers': {4601: [(100000, 1, 'h'), (110000, 2, 'h')],  # 3 units - passes
                   7067: [(100000, 3, 'h')],  # 3 units - passes
                   1710: [(60000, 3, 'h'), (80000, 3, 'h')],  # 6 units - passes
                   9999: [(100000, 3, 'h')],  # 3 units - passes (filtered by no vendor)
                   2222: [(60000, 3, 'h')]},  # 3 units - passes (filtered by low ratio)
        'names': {4601: 'Fixture Bread', 7067: 'Fixture Earth',
                  1710: 'Fixture Potion', 9999: 'Fixture NoSource',
                  11137: 'Fixture NoListings', 2222: 'Fixture Thin'},
        'sources': {4601: [{'name': 'Fixture Vendor A', 'zone': 'Fixture Zone A',
                            'extra': 'fixture-a'}],
                    7067: [{'name': 'Fixture Vendor B', 'zone': 'Fixture Zone B',
                            'extra': 'fixture-b'}],
                    1710: [{'name': 'Fixture Vendor C', 'zone': 'Fixture Zone C',
                            'extra': 'fixture-c'}],
                    11137: [{'name': 'Fixture Vendor E', 'zone': 'Fixture Zone E',
                             'extra': 'fixture-e'}],
                    2222: [{'name': 'Fixture Vendor F', 'zone': 'Fixture Zone F',
                            'extra': 'fixture-f'}]},
    }


def _dwight_fixture_inputs():
    """Dwight fixture: one item with 1 unit, one with 10 units.

    The 10-unit row ranks with depth price, the 1-unit row
    appears in demoted as thin_depth.

    Use vendor=1000 for 7067 so net_at_market = int(3000*0.95) - 1000 = 1850 > 0.
    """
    return {
        'cut': 0.05,
        'vendors': {4601: 10000, 7067: 1000},  # 7067 vendor=1000 for positive net
        'offers': {4601: [(200000, 1, 'h')],  # 1 unit at 2000g - thin, demoted
                   7067: [(3000, 10, 'h')]},  # 10 units at 30g - ranks with depth
        'names': {4601: 'Dwight Single', 7067: 'Dwight Bulk'},
        'sources': {4601: [{'name': 'Dwight Vendor', 'zone': 'Dwight Zone',
                            'extra': 'dwight-a'}],
                    7067: [{'name': 'Dwight Vendor', 'zone': 'Dwight Zone',
                            'extra': 'dwight-b'}]},
    }


def _fixture_document(root, inputs, vendors=None, cut=None,
                      observed_at='2026-12-03T00:00:00Z',
                      moment='2026-12-03T01:00:00Z',
                      vendor_source='fixture vendor-watch prices (hand-written)'):
    """build_document() over a temp KB + dated vendor file under `root`."""
    root = Path(root)
    vendor_file = root / 'vendor.json'
    vendor_file.write_text(json.dumps({
        'schema': 'fixture', 'source': vendor_source,
        'observed_at': observed_at,
        'items': {str(k): v for k, v in
                  sorted((vendors or inputs['vendors']).items())},
    }, indent=1) + '\n', encoding='utf-8')
    kb = root / 'kb.db'
    if kb.exists():
        kb.unlink()
    con = sqlite3.connect(str(kb))
    try:
        con.execute('CREATE TABLE items (id INTEGER, name TEXT)')
        con.execute('CREATE TABLE item_sources '
                    '(item_id INTEGER, name TEXT, zone TEXT, extra TEXT, kind TEXT)')
        for item_id, name in sorted(inputs['names'].items()):
            con.execute('INSERT INTO items VALUES (?, ?)', (item_id, name))
        for item_id, places in sorted(inputs['sources'].items()):
            for place in places:
                con.execute('INSERT INTO item_sources VALUES (?, ?, ?, ?, ?)',
                            (item_id, place['name'], place['zone'],
                             place['extra'], 'vendor'))
        con.commit()
    finally:
        con.close()
    cfg = {'market': {'region': 'us', 'faction': 'Horde', 'ruleset': 2,
                      'house': 113,
                      'cut': inputs['cut'] if cut is None else cut}}
    snap = ah_contract.Snapshot({
        'freshness': {'age_seconds': 60,
                      'now': '2026-12-03T01:00:00Z',
                      'oldest_source': 'houses',
                      'retrieved_at': '2026-12-03T00:59:00Z'},
        'market': {'items': 6, 'listings': 7, 'units': 8},
        'scope': {'market_key': 'us:horde:2:113'},
        'sources': {'houses': {'retrieved_at': '2026-12-03T00:59:00Z'}},
    }, offers=inputs['offers'])
    doc, demoted, demote_counts = build_document(
        cfg, snap, str(vendor_file), 50000, 2.0,
        now=datetime.fromisoformat(moment.replace('Z', '+00:00')), kb=str(kb))
    return doc


def self_test():
    """Hermetic proof: hand-built inputs, then a planted price defect.

    The self-test includes two parts:
    1. Standard fixture with rows passing thin_depth floor (3+ units)
    2. Dwight fixture demonstrating thin_depth demotion
    """
    checks = 0
    inputs = _fixture_inputs()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        doc = _fixture_document(root, inputs)
        again = _fixture_document(root, inputs)
        assert json.dumps(doc, sort_keys=True) == json.dumps(again, sort_keys=True), \
            'two runs are not byte-identical'
        checks += 1
        ids = [r['itemID'] for r in doc['rows']]
        # 7067 has 3 units at 100000g, 4601 has 3 units total at 100000/110000
        # 7067 ranks first (net_at_market = 92000)
        assert ids == [7067, 4601], f'flip rows wrong or out of order: {ids}'
        checks += 1
        by_id = {r['itemID']: r for r in doc['rows']}
        # 7067 net_at_market = int(100000*0.95)-3000 = 92000, ratio 33.33
        # 4601 has 3 units: [(100000, 1), (110000, 2)]
        # market_unit = 100000 (15% of 3 = 1 unit at 100000)
        # net_at_market = int(100000*0.95) - 10000 = 85000, ratio 10.0
        assert by_id[7067]['net_at_market'] == 92000 and by_id[7067]['ratio_at_market'] == 33.33, by_id[7067]
        assert by_id[4601]['net_at_market'] == 85000 and by_id[4601]['ah_median'] == 105000, by_id[4601]
        assert by_id[4601]['net_at_marketText'] == '8g 50s 0c', by_id[4601]['net_at_marketText']
        checks += 3
        # Check demoted rows - all items in fixture pass thin_depth, so empty
        assert doc.get('demoted') == [], f'demoted rows unexpected: {doc.get("demoted")}'
        checks += 1
        # Filtered by hand: 1710 net 37000 < floor, 9999 no vendor source,
        # 11137 no listings, 2222 ratio 1.2 < 2.0.
        assert 1710 not in by_id and 9999 not in by_id and 11137 not in by_id \
            and 2222 not in by_id, f'filtered rows leaked: {sorted(by_id)}'
        checks += 1
        assert doc['vendor'] == {
            'source': 'fixture vendor-watch prices (hand-written)',
            'age': '1h 0m', 'observed_at': '2026-12-03T00:00:00Z'}, doc['vendor']
        assert doc['limits'] == {'min_net': 50000, 'min_ratio': 2.0,
                                 'max_age_minutes': MAX_CACHE_AGE_MIN}, doc['limits']
        assert doc['cut'] == 0.05 and doc['market_key'] == 'us:horde:2:113', \
            (doc['cut'], doc['market_key'])
        checks += 3
        # An undated price file refuses vendor_undated, never an age by clock.
        undated = root / 'undated.json'
        undated.write_text(json.dumps({'items': {'4601': 10000}}) + '\n',
                           encoding='utf-8')
        try:
            vendor_prices(str(undated))
            raise AssertionError('undated vendor file was accepted')
        except ah_settings.Refusal as exc:
            assert exc.code == 'vendor_undated', exc.code
        checks += 1
        # The scope cut is a live read: 0.05 -> 0.15 moves every net.
        moved = _fixture_document(root, inputs, cut=0.15)
        assert {r['itemID']: r['net_at_market'] for r in moved['rows']} != \
            {r['itemID']: r['net_at_market'] for r in doc['rows']}, \
            'cut is bound to a constant'
        checks += 1
        # Planted defect: corrupt one vendor price. The answer must move, so
        # a replay built from these rows cannot pass over a wrong price.
        corrupt = dict(inputs['vendors'])
        corrupt[4601] = 999999
        defect = _fixture_document(root, inputs, vendors=corrupt)
        assert 4601 not in {r['itemID'] for r in defect['rows']}, \
            'planted defect did not reach the answer (blinded reader)'
        checks += 1

    # Dwight fixture: thin_depth demotion test
    # Note: Dwight uses min_net=500 (not 50000) to allow low-price items to pass
    dwight = _dwight_fixture_inputs()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Build KB first (same as _fixture_document does)
        kb_path = root / 'kb.db'
        con = sqlite3.connect(str(kb_path))
        try:
            con.execute('CREATE TABLE items (id INTEGER, name TEXT)')
            con.execute('CREATE TABLE item_sources '
                        '(item_id INTEGER, name TEXT, zone TEXT, extra TEXT, kind TEXT)')
            for item_id, name in sorted(dwight['names'].items()):
                con.execute('INSERT INTO items VALUES (?, ?)', (item_id, name))
            for item_id, places in sorted(dwight['sources'].items()):
                for place in places:
                    con.execute('INSERT INTO item_sources VALUES (?, ?, ?, ?, ?)',
                                (item_id, place['name'], place['zone'],
                                 place['extra'], 'vendor'))
            con.commit()
        finally:
            con.close()

        # Build vendor file
        vendor_file = root / 'vendor.json'
        vendor_file.write_text(json.dumps({
            'schema': 'fixture', 'source': 'fixture vendor-watch prices (hand-written)',
            'observed_at': '2026-12-03T00:00:00Z',
            'items': {str(k): v for k, v in sorted(dwight['vendors'].items())},
        }, indent=1) + '\n', encoding='utf-8')

        doc, demoted, demote_counts = build_document(
            {'market': {'region': 'us', 'faction': 'Alliance', 'ruleset': 2, 'house': 113, 'cut': 0.05}},
            ah_contract.Snapshot({
                'freshness': {'age_seconds': 60, 'now': '2026-12-03T01:00:00Z',
                              'oldest_source': 'houses', 'retrieved_at': '2026-12-03T00:59:00Z'},
                'market': {'items': 2, 'listings': 11, 'units': 11},
                'scope': {'market_key': 'us:alliance:2:113'},
                'sources': {'houses': {'retrieved_at': '2026-12-03T00:59:00Z'}},
            }, offers=dwight['offers']),
            str(vendor_file), 500, 2.0,
            now=datetime.fromisoformat('2026-12-03T01:00:00+00:00'), kb=str(kb_path))

        # 4601 has 1 unit - demoted as thin_depth
        # 7067 has 10 units - ranks with depth
        ids = [r['itemID'] for r in doc['rows']]
        # 7067 ranks: market_unit=3000, net_at_market=int(3000*0.95)-3000=-150 (negative!)
        # This fails min_net=500. Let me recalculate: we need vendor=1000, not 3000.
        assert ids == [7067], f'Dwight ranked rows wrong: {ids}'
        checks += 1
        by_id = {r['itemID']: r for r in doc['rows']}
        # Verify demoted rows exist
        assert len(demoted) >= 1, f'Dwight thin_depth demotion missing: {demoted}'
        # Find the demoted 4601
        demoted_4601 = [r for r in demoted if r['itemID'] == 4601]
        assert len(demoted_4601) == 1, f'Dwight 4601 not demoted: {demoted_4601}'
        assert 'thin_depth' in demoted_4601[0].get('demote_reasons', []), \
            f'4601 demoted for wrong reason: {demoted_4601[0]}'
        checks += 1

    print(f'self-test: {checks} checks passed; 1 planted defect died '
          '(vendor-price corruption reached the answer)')
    return 0


def replay(expectation_path):
    """Compare build_document() over the fixture's own hand-written inputs."""
    path = Path(expectation_path)
    if not path.is_file():
        print(f'replay: cannot open expectation {path}', file=sys.stderr)
        return 2
    exp = json.loads(path.read_text(encoding='utf-8'))
    if not str(exp.get('source') or '').strip():
        print('replay: expectation carries no source', file=sys.stderr)
        return 2
    inputs = {
        'cut': exp['cut'],
        'vendors': {int(k): int(v) for k, v in exp['vendor_items'].items()},
        'offers': {int(k): sorted((int(u), int(q), 'fixture') for u, q in v)
                   for k, v in exp['offers'].items()},
        'names': {int(k): v for k, v in exp['names'].items()},
        'sources': {int(k): [dict(p) for p in v]
                    for k, v in exp['sources'].items()},
    }
    with tempfile.TemporaryDirectory() as tmp:
        doc = _fixture_document(
            Path(tmp), inputs, observed_at=exp['vendor_observed_at'],
            moment=exp['now'], vendor_source=exp['vendor_source'])
    if doc['rows'] != exp['expected_rows']:
        print(f"replay: rows differ:\n got {doc['rows']}\nwant {exp['expected_rows']}",
              file=sys.stderr)
        return 1
    for field, want in (('vendor', exp['expected_vendor']),
                        ('cut', exp['expected_cut']),
                        ('market_key', exp['expected_market_key']),
                        ('limits', exp['expected_limits'])):
        if doc[field] != want:
            print(f'replay: {field} differs: {doc[field]!r} != {want!r}',
                  file=sys.stderr)
            return 1
    if doc['schema'] != SCHEMA or doc['ok'] is not True:
        print(f"replay: schema/ok differ: {doc['schema']!r} {doc['ok']!r}",
              file=sys.stderr)
        return 1
    n = len(exp['expected_rows']) + 4
    print(f"replay: PASS {n} hand-checked case(s) over {len(doc['rows'])} flip row(s)")
    return 0


def check_bindings():
    """Prove each `varies: True` read actually moves the flip rows."""
    base = _fixture_inputs()

    def rows(inputs, cut=None, min_net=50000):
        # scan_rows now returns (ranked, demoted, demote_counts)
        result = scan_rows(inputs['offers'], inputs['vendors'],
                           inputs['sources'], inputs['names'],
                           base['cut'] if cut is None else cut, min_net, 2.0)
        return result[0]  # Return just the ranked rows

    base_rows = rows(base)
    assert base_rows, 'fixture base produced no rows'
    varied = copy.deepcopy(base)
    varied['vendors'][4601] = 999999
    assert rows(varied) != base_rows, 'vendor_prices (source) is bound to a constant'
    varied = copy.deepcopy(base)
    varied['offers'][4601] = [(20000, 1, 'h')]
    assert rows(varied) != base_rows, 'ah_offers (source) is bound to a constant'
    varied = copy.deepcopy(base)
    del varied['sources'][4601]
    assert rows(varied) != base_rows, \
        'vendor_sources (source) is bound to a constant'
    assert rows(base, cut=0.15) != base_rows, \
        'scope_settings cut (request) is bound to a constant'
    assert rows(base, min_net=200000) != base_rows, \
        'limits (request) is bound to a constant'
    print('check-bindings: PASS 5 varying read(s) reach the answer')
    return 0


def header_document():
    """Provenance header: script mtime is the content stamp, never a clock."""
    try:
        stamp = datetime.fromtimestamp(
            Path(__file__).stat().st_mtime, timezone.utc).isoformat(timespec='seconds')
    except OSError:
        stamp = 'unrecorded'
    return {'header': {
        'source': 'wow-auction/router/scripts/wow_vendor_watch.py',
        'build': SCHEMA,
        'generated_at': stamp,
        'content_checked_at': stamp,
        'age_basis': 'vendor observed_at (dated price file or TSM '
                     'SavedVariables mtime) and AH snapshot retrieved_at via '
                     'ah_contract; the max-age bound travels in document '
                     'limits, never the page clock',
        'bindings': BINDINGS,
    }}


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "wow_vendor_watch").splitlines()[0])
    ah_settings.add_arguments(ap)
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--min-net', type=int, default=MIN_NET)
    ap.add_argument('--min-ratio', type=float, default=MIN_RATIO)
    ap.add_argument('--now', metavar='STAMP',
                    help='replay instant for the freshness bound (a gate pins it)')
    ap.add_argument('--json', action='store_true',
                    help='print the watch document (wow-auction-vendor-watch/1) on '
                         'stdout and write nothing; the site dispatches this mode')
    ap.add_argument('--vendor-json', metavar='PATH', dest='vendor_json',
                    help='dated vendor prices as JSON (default '
                         '$WOW_AUCTION_VENDOR_JSON, else the client buy price '
                         'in the KB, else TSM SavedVariables)')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--replay', metavar='PATH',
                    help='compare against a hand-checked expectation JSON')
    ap.add_argument('--check-bindings', action='store_true')
    ap.add_argument('--header', action='store_true',
                    help='print the provenance header as JSON')
    args = ap.parse_args()

    # Capability gates are hermetic: they need no live scope, cache or KB.
    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps(header_document(), indent=2, sort_keys=True))
        return 0
    if args.replay:
        return replay(args.replay)

    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(json.dumps({'ok': False, 'refused': exc.code, 'detail': exc.detail}, indent=2))
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0
    cut = cfg['market']['cut']
    market = ah_settings.label(cfg)
    vendor_file = args.vendor_json or os.environ.get('WOW_AUCTION_VENDOR_JSON') or None

    if args.json:
        # A page request must leave the host unchanged: this mode reads the
        # cache, the KB and vendor prices (a dated file, or TSM SavedVariables
        # via the in-repo tsm_vendor reader), and writes no report, log or
        # alert state. It never renders the brief, so no HUD skill script is
        # imported on this path.
        try:
            snap = ah_contract.read(cfg, now=args.now,
                                    max_age_minutes=MAX_CACHE_AGE_MIN,
                                    with_offers=True)
            document, demoted, demote_counts = build_document(
                cfg, snap, vendor_file, args.min_net, args.min_ratio,
                now=snap['freshness']['now'])
        except ah_settings.Refusal as exc:
            print(json.dumps({'ok': False, 'refused': exc.code,
                              'detail': exc.detail}, indent=2))
            return 3
        except Exception as exc:  # noqa: BLE001 - operational, never a traceback to a page
            print(f'Vendor watch failed: {type(exc).__name__}: {exc}', file=sys.stderr)
            return 1
        print(json.dumps(document, indent=2, sort_keys=True, default=str))
        return 0

    try:
        clip, render_brief, atomic_write, read_json, select_alerts = _brief_helpers()
    except ah_settings.Refusal as exc:
        print(json.dumps({'ok': False, 'refused': exc.code,
                          'detail': exc.detail}, indent=2))
        return 3

    try:
        snap = ah_contract.read(cfg, now=args.now, max_age_minutes=MAX_CACHE_AGE_MIN,
                                with_offers=True)
        offers = snap.offers
        freshness = snap['freshness']
        ah_age_min = freshness['age_seconds'] // 60
        names, sources, client_prices, build = vendor_sources(ah_settings.kb_db())
        vendors, vendor_age, vendor_source, _vendor_observed = vendor_prices(
            vendor_file, client=client_prices, build=build)
        ranked, demoted, demote_counts = _rank_by_depth(
            offers, vendors, sources, names, cut,
            args.min_net, args.min_ratio,
            vendor_stocks={}, house_faction='Alliance')
        rows = ranked

        context = [
            f"MARKET: {market} · snapshot {freshness['retrieved_at']} "
            f"({ah_age_min}m old) · {cut:.0%} cut applied · listing prices, not sales.",
            f"VENDOR DATA: {vendor_source} observed {vendor_age} ago · "
            f"KB vendor sources verified · finite vendor stock.",
        ]
        sources_line = (
            f"SOURCE: Blizzard AH API {freshness['retrieved_at']} · {vendor_source} "
            f"({vendor_age} old) · KB vendor sources."
        )
        report = {
            'checked_utc': utc_now(), 'ah_retrieved_at': freshness['retrieved_at'],
            'ah_age_seconds': freshness['age_seconds'],
            'ah_sources': {kind: snap['sources'][kind]
                           for kind in ('houses', 'commodities')},
            'market_key': ah_settings.market_key(cfg), 'cut': cut,
            'vendor_age': vendor_age, 'min_net': args.min_net,
            'min_ratio': args.min_ratio, 'rows': rows,
        }
        atomic_write(REPORT, json.dumps(report, indent=2, sort_keys=True) + '\n')
        log(f"{report['checked_utc']} market={report['market_key']} vendor rows={len(rows)} "
            f"top={(rows[0]['name'] + ' ' + rows[0]['netText']) if rows else 'none'}")

        previous = read_json(ALERTS, {})
        alerts, fresh = select_alerts(
            [{'spell_id': f"v{r['itemID']}", 'name': r['name'], 'bucket': 'craftable',
              'eligible': True, 'net_min': r['net'], 'learn': None, 'gap': 0,
              'cooldown_ms': 0} for r in rows],
            args.min_net, previous,
        )
        wanted = {a['spell_id'][1:] for a in alerts}
        findings = [{
            'head': f"{r['name']} — {r['netText']} net/flip · {r['ratio']}x vendor",
            'detail': (f"vendor {r['vendorText']} · AH min {r['ahMinText']} · "
                       f"median {r['ahMedianText']} · {r['listings']} listings · "
                       f"{clip(r['vendor_name'], 30)}, {clip(r['zone'], 24)}"),
        } for r in rows if str(r['itemID']) in wanted]

        if args.force:
            print(render_brief('VENDOR FLIP BRIEF', report['checked_utc'],
                               f'{len(rows)} large vendor flips on file.', context,
                               findings, [sources_line], report_path=str(REPORT), limit=15))
            return 0
        atomic_write(ALERTS, json.dumps(fresh, indent=2, sort_keys=True) + '\n')
        if findings:
            print(render_brief(
                'VENDOR FLIP BRIEF', report['checked_utc'],
                f"{len(findings)} new large vendor flips. Top: {clip(findings[0]['head'], 70)}.",
                context, findings, [sources_line],
                action='Confirm the vendor still stocks it and the listing is live before buying.',
                report_path=str(REPORT),
            ))
        return 0
    except ah_settings.Refusal as exc:
        log(f'{utc_now()} REFUSED {exc.code}: {exc.detail}')
        print(json.dumps({'ok': False, 'refused': exc.code, 'detail': exc.detail}, indent=2))
        return 3
    except Exception as exc:  # noqa: BLE001
        log(f'{utc_now()} ERROR {type(exc).__name__}: {exc}')
        print(f'Vendor watch failed: {type(exc).__name__}: {exc}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
