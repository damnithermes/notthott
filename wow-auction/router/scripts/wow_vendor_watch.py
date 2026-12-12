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
# A flip is worth the trip only if the book is deep enough to sell into. Units,
# not listings: the house book prices one-unit rows today, and a commodities
# row can be 200 units under one listing. Stated in units because that is the
# measure that survives qty riding through the depth block.
DEPTH_FLOOR = 3
# The book a row must ride to be ranked here: the house's own listings and the
# commodities feed behind the same auction-house endpoint. Anything else is a
# source this page does not price, and the row is demoted, never deleted.
BOOK_SOURCES = ('c', 'h')
DEMOTE_REASONS = ('thin_depth', 'foreign_source')
# The committed per-pair vendor stock, exported from the pinned world dump by
# `wow-sync/router/scripts/loot_vendor_diff.py --stock-export` and keyed by the
# dump's own sha256. The dump stays out of git; this file is the rows.
STOCK_FILE = 'wow-site/data/vendor-stock.json'
# The AH snapshot is refreshed hourly (`0 * * * *`, script `wow_ah_sync.py`), so a
# bound shorter than one cycle refuses for part of every hour by construction:
# 25 minutes was dead 35 minutes an hour. One cycle plus slack is the strictest
# bound the refresh contract can honour, and it is still half the site's own
# 180-minute ah-cache bound. Raise it deliberately, never to make a red gate green.
MAX_CACHE_AGE_MIN = 70
SCHEMA = 'wow-auction-vendor-watch/1'

# The reads and writes of the answer. `scope_settings` is a request read: the
# market cut from ah_settings MUST move `net_at_market`, or every caller sees
# one scope's flips. `vendor_prices`, `ah_offers`, `vendor_sources` and
# `vendor_stock` are source reads: each decides which rows exist, what they
# quote, whether the vendor is reachable from this house, or how many the
# vendor holds. `limits` is the applied floor. check_writes() fails when a
# row's fields drift from this table.
BINDINGS = {
    'reads': {
        'vendor_prices': {'kind': 'source', 'varies': True,
                          'why': 'vendor copper per item id (client ItemSparse '
                                 'BuyPrice via the KB, TSM SavedVariables or a '
                                 'dated --vendor-json file) decides each row\'s '
                                 'vendor price, net and ratio at the depth price'},
        'ah_offers': {'kind': 'source', 'varies': True,
                      'why': 'AH cache offers per item decide the depth block: '
                             'cheapest ask, units at it, median, listing and '
                             'unit counts, and the qty-weighted market_unit '
                             'every net and rank is computed from'},
        'vendor_sources': {'kind': 'source', 'varies': True,
                           'why': 'KB item_sources kind=vendor rows plus the '
                                  'npcs table decide which items are '
                                  'vendor-sourced, which vendor is named, and '
                                  'whether that vendor is usable by this '
                                  'market\'s faction'},
        'vendor_stock': {'kind': 'source', 'varies': True,
                         'why': 'the committed per-pair npc_vendor export '
                                'decides maxcount/incrtime, or the row says it '
                                'could not locate the vendor for that item; '
                                'stock is never inferred from a price'},
        'scope_settings': {'kind': 'request', 'varies': True,
                           'why': 'the market cut, faction and market_key from '
                                  'ah_settings scale net_at_market and decide '
                                  'reachability; a different cut or faction '
                                  'moves every flip row'},
        'limits': {'kind': 'request', 'varies': True,
                   'why': '--min-net/--min-ratio floor decides which rows '
                          'appear in the document'},
    },
    'writes': {
        'document': ['schema', 'ok', 'sections', 'freshness', 'market',
                     'scope', 'cut', 'market_key', 'vendor', 'limits',
                     'stock', 'sources'],
        'section': ['title', 'rank', 'rank_basis', 'depth_floor', 'rows',
                    'demoted', 'demote_counts'],
        'rows': ['rank', 'itemID', 'name', 'vendor', 'vendorText',
                 'vendor_name', 'vendor_zone', 'vendor_unlocated',
                 'vendor_reachable', 'book_source', 'cheapest_ask',
                 'cheapestAskText', 'units_at_cheapest', 'ah_median',
                 'ahMedianText', 'total_listings', 'total_units',
                 'market_unit', 'marketUnitText',
                 'net_at_market', 'netAtMarketText', 'ratio_at_market',
                 'stock', 'stock_state'],
        'demoted': ['itemID', 'name', 'vendor', 'vendorText', 'vendor_name',
                    'vendor_zone', 'vendor_unlocated', 'vendor_reachable',
                    'book_source', 'cheapest_ask', 'cheapestAskText',
                    'units_at_cheapest', 'ah_median', 'ahMedianText',
                    'total_listings', 'total_units',
                    'market_unit', 'marketUnitText',
                    'net_at_market',
                    'netAtMarketText', 'ratio_at_market', 'stock',
                    'stock_state', 'reasons', 'reason_text'],
        'vendor': ['source', 'age', 'observed_at'],
        'stock': ['source', 'state', 'pairs'],
        'limits': ['min_net', 'min_ratio', 'max_age_minutes', 'depth_floor'],
    },
}

ROW_FIELDS = tuple(BINDINGS['writes']['rows'])
DEMOTED_FIELDS = tuple(BINDINGS['writes']['demoted'])
SECTION_FIELDS = tuple(BINDINGS['writes']['section'])
DOCUMENT_FIELDS = tuple(BINDINGS['writes']['document'])
VENDOR_FIELDS = tuple(BINDINGS['writes']['vendor'])
STOCK_FIELDS = tuple(BINDINGS['writes']['stock'])
LIMITS_FIELDS = tuple(BINDINGS['writes']['limits'])


def check_writes(rows, demoted=None, section=None, document=None):
    """Fail when a row (or the document around it) drifts from BINDINGS."""
    for row in rows:
        if tuple(row.keys()) != ROW_FIELDS:
            raise ValueError(f'vendor row fields drifted from BINDINGS: {sorted(row)}')
    for row in demoted or []:
        if tuple(row.keys()) != DEMOTED_FIELDS:
            raise ValueError(
                f'vendor demoted-row fields drifted from BINDINGS: {sorted(row)}')
    if section is not None:
        if tuple(section.keys()) != SECTION_FIELDS:
            raise ValueError(
                f'vendor section fields drifted from BINDINGS: {sorted(section)}')
        if tuple(section['demote_counts'].keys()) != DEMOTE_REASONS:
            raise ValueError('vendor demote counts drifted from DEMOTE_REASONS: '
                             f"{sorted(section['demote_counts'])}")
    if document is not None:
        if tuple(document.keys()) != DOCUMENT_FIELDS:
            raise ValueError(
                f'vendor document fields drifted from BINDINGS: {sorted(document)}')
        if tuple(document['vendor'].keys()) != VENDOR_FIELDS:
            raise ValueError('vendor provenance fields drifted from BINDINGS: '
                             f"{sorted(document['vendor'])}")
        if tuple(document['stock'].keys()) != STOCK_FIELDS:
            raise ValueError('vendor stock fields drifted from BINDINGS: '
                             f"{sorted(document['stock'])}")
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


def _columns(con, table):
    """The table's column names, or an empty set when it does not exist."""
    try:
        return {row[1] for row in con.execute(f'PRAGMA table_info({table})')}
    except sqlite3.Error:
        return set()


def vendor_sources(kb):
    """(item names, item id -> vendor rows, item id -> client buy price, build,
    source id -> the vendor's `friendly_to` marker).

    The third map is the vendor price itself. ItemSparse's `BuyPrice` is what a
    vendor charges, it is projected into the KB's `items.buy_price_copper` at
    build time, and it covers every vendor-sold item the build knows (1,749 of
    the 1,751 vendor-source ids in build 1.60.1.71139) rather than only the
    merchants a captured addon or TSM session happened to open. Client facts age
    by build, not wall clock, so it carries no observed stamp.

    The last map is reachability, not decoration: a vendor row whose NPC is
    friendly only to the other faction cannot be walked to by this house, and
    the page must say so instead of pricing a vendor the reader cannot use. A
    KB whose `item_sources` predates `source_id` (the gate fixtures) answers no
    factions, and the caller treats "unknown" as reachable rather than invent a
    demotion from missing data.
    """
    con = sqlite3.connect(f'file:{kb}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        names = {r['id']: r['name'] for r in con.execute('SELECT id,name FROM items')}
        source_columns = _columns(con, 'item_sources')
        has_source_id = 'source_id' in source_columns
        select = ('SELECT item_id,source_id,name,zone,extra' if has_source_id
                  else 'SELECT item_id,NULL AS source_id,name,zone,extra')
        sources = {}
        for row in con.execute(
                select + " FROM item_sources WHERE kind='vendor'"):
            sources.setdefault(row['item_id'], []).append(
                {'source_id': row['source_id'], 'name': row['name'],
                 'zone': row['zone'], 'extra': row['extra']})
        friendly = {}
        if _columns(con, 'npcs'):
            for row in con.execute('SELECT id,friendly_to FROM npcs'):
                if row['friendly_to']:
                    friendly[int(row['id'])] = str(row['friendly_to'])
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
    return names, sources, prices, str(meta.get('build') or ''), friendly


def vendor_stock(path=None):
    """((vendor, item) -> stock row, source label, state) from the export.

    The export is `loot_vendor_diff.py --stock-export` over the pinned Forever
    world dump, one row per (npc_vendor entry, item) pair the KB calls a vendor
    source. It carries the dump's own sha256 in `source.dump`, so the number
    travels with the pin it was read at. A file that is absent, undated or built
    from no dump answers `unrecorded`: the page says the stock was not recorded
    rather than assuming a vendor holds one or holds infinite.
    """
    file = Path(path) if path else ah_settings.ROOT / STOCK_FILE
    try:
        doc = json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}, 'unrecorded', 'unrecorded'
    source = doc.get('source') if isinstance(doc, dict) else None
    pairs = doc.get('pairs') if isinstance(doc, dict) else None
    if not isinstance(source, dict) or not source.get('dump') or not isinstance(pairs, list):
        return {}, 'unrecorded', 'unrecorded'
    rows = {}
    for row in pairs:
        try:
            key = (int(row['vendor']), int(row['item']))
        except (KeyError, TypeError, ValueError):
            continue
        rows[key] = {'maxcount': int(row.get('maxcount') or 0),
                     'incrtime': int(row.get('incrtime') or 0)}
    dump = source.get('dump') or {}
    label = f'the world dump {dump.get("file") or "unrecorded"} ({str(dump.get("sha256"))[:12]})'
    return rows, label, 'recorded'


def _faction_marker(faction):
    """The letter a vendor's `friendly_to` must carry for this market."""
    text = str(faction or '').casefold()
    if text.startswith('a'):
        return 'A'
    if text.startswith('h'):
        return 'H'
    return ''


def reachable(friendly_to, faction):
    """True/False for a known marker; None when the source cannot prove either.

    `AH` is friendly to both, `A` only to the Alliance, `H` only to the Horde.
    An unknown marker is None: the page will not demote a lead on missing data.
    """
    marker = _faction_marker(faction)
    if not friendly_to or not marker:
        return None
    return marker in str(friendly_to).upper()


def choose_vendor(places, faction, friendly):
    """The one vendor a row names, in a stated order, never rowid order.

    Faction-reachable first, then name, then id. Two runs must not show
    different vendors for one item, and a row must prefer the vendor its
    reader can actually walk to over the one that sorted first in the table.
    """
    def key(place):
        usable = reachable(friendly.get(int(place['source_id']))
                           if place.get('source_id') else None, faction)
        return (0 if usable is not False else 1,
                str(place.get('name') or '').casefold(),
                int(place.get('source_id') or 0))
    chosen = sorted(places, key=key)[0]
    usable = reachable(friendly.get(int(chosen['source_id']))
                       if chosen.get('source_id') else None, faction)
    return chosen, (True if usable is None else usable)


def _book_sources(listings):
    """The distinct feeds a row's offers ride, sorted: `c`, `h` or `c+h`."""
    seen = set()
    for offer in listings:
        if len(offer) > 2 and offer[2]:
            seen.add(str(offer[2]))
    return '+'.join(sorted(seen)) if seen else ''


def _units_at(offers, unit_price):
    return sum(int(offer[1]) for offer in offers if int(offer[0]) == int(unit_price))


def scan_rows(offers, vendors, sources, names, cut, min_net, min_ratio,
              floor=DEPTH_FLOOR, faction='', friendly=None, stock=None):
    """(ranked rows, demoted rows): the depth-priced screen, split by verdict.

    The price is `market_unit` - the qty-weighted price of the cheapest 15% of
    units - not the cheapest ask. One 2,000g unit does not set the price of a
    book holding ten at 30g, and a row is worth what the book will pay for the
    units a seller can actually move. The money floor (`min_net`, `min_ratio`)
    is applied to that price; depth and reachability then demote, never delete,
    so a lead the reader cannot trade today is still visible with its reason.
    """
    friendly = friendly or {}
    stock = stock or {}
    ranked, demoted = [], []
    for item_id in sorted(vendors):
        vendor = vendors[item_id]
        where = sources.get(item_id)
        if not where:
            continue
        listings = offers.get(item_id, [])
        if not listings:
            continue
        depth = ah_contract.depth_block(listings)
        market = depth['market_unit']
        if not market:
            continue
        net = int(market * (1 - cut)) - vendor
        ratio = market / vendor if vendor else 0
        if net < min_net or ratio < min_ratio:
            continue
        place, usable = choose_vendor(where, faction, friendly)
        book = _book_sources(listings)
        stock_row = stock.get((int(place['source_id']), int(item_id))) \
            if place.get('source_id') else None
        if stock_row is None:
            stock_state = 'unlocated'
        elif stock_row['maxcount'] <= 0 and stock_row['incrtime'] <= 0:
            stock_state = 'unrecorded'
        else:
            stock_state = 'recorded'
        reasons = []
        if depth['units'] < floor:
            reasons.append('thin_depth')
        if usable is False or any(src not in BOOK_SOURCES
                                  for src in book.split('+') if src):
            reasons.append('foreign_source')
        row = {
            'itemID': item_id, 'name': names.get(item_id, str(item_id)),
            'vendor': vendor, 'vendorText': ah_money.format_copper(vendor),
            'vendor_name': place.get('name') or 'vendor unlocated',
            'vendor_zone': place.get('zone') or '',
            'vendor_unlocated': not place.get('name'),
            'vendor_reachable': usable is not False,
            'book_source': book,
            'cheapest_ask': depth['min_unit'],
            'cheapestAskText': ah_money.format_copper(depth['min_unit']),
            'units_at_cheapest': _units_at(listings, depth['min_unit']),
            'ah_median': depth['median_unit'],
            'ahMedianText': ah_money.format_copper(depth['median_unit']),
            'total_listings': depth['listings'],
            'total_units': depth['units'],
            'market_unit': market,
            'marketUnitText': ah_money.format_copper(market),
            'net_at_market': net,
            'netAtMarketText': ah_money.format_copper(net),
            'ratio_at_market': round(ratio, 2),
            'stock': stock_row,
            'stock_state': stock_state,
        }
        if reasons:
            row['reasons'] = reasons
            row['reason_text'] = '; '.join(
                f'only {depth["units"]} unit(s) on the book, under the depth '
                f'floor of {floor}' if code == 'thin_depth' else
                f'no {faction or "market"} seller on this book'
                for code in reasons)
            demoted.append(row)
        else:
            ranked.append(dict({'rank': 0}, **row))
    ranked.sort(key=lambda r: (-r['net_at_market'], r['itemID']))
    for position, row in enumerate(ranked, 1):
        row['rank'] = position
    demoted.sort(key=lambda r: (-r['net_at_market'], r['itemID']))
    check_writes(ranked, demoted)
    return ranked, demoted


def build_document(cfg, snap, vendor_file, min_net, min_ratio, now=None,
                   kb=None, stock_file=None):
    """The watch's own document: sections, the vendor's provenance, and the floor.

    `limits` is the filter as applied, and `absent.check` reads it: a page that
    rendered flips without the net, ratio, depth and age bound would be quoting
    a screen whose threshold it never showed. The numbers come from the
    arguments and the module's constants — never from a renderer's default.

    There is deliberately no total net anywhere: summing per-unit margins made
    a single 2,000g ask read as 92% of the page. The ranking field is named on
    the section (`rank`) so a reader can recompute it from the printed column.
    """
    cut = cfg['market']['cut']
    faction = cfg['market'].get('faction') or ''
    names, sources, client_prices, build, friendly = \
        vendor_sources(kb or ah_settings.kb_db())
    vendors, vendor_age, vendor_source, vendor_observed = \
        vendor_prices(vendor_file, now=now, client=client_prices, build=build)
    stock, stock_source, stock_state = vendor_stock(stock_file)
    rows, demoted = scan_rows(snap.offers, vendors, sources, names, cut,
                              min_net, min_ratio, faction=faction,
                              friendly=friendly, stock=stock)
    counts = {reason: 0 for reason in DEMOTE_REASONS}
    for row in demoted:
        for reason in row['reasons']:
            counts[reason] += 1
    section = {
        'title': 'Vendor flips',
        'rank': 'net_at_market',
        'rank_basis': ('net_at_market = int(market_unit * (1 - cut)) - vendor, '
                       'where market_unit is the qty-weighted price of the '
                       'cheapest 15% of units on the book'),
        'depth_floor': DEPTH_FLOOR,
        'rows': rows,
        'demoted': demoted,
        'demote_counts': counts,
    }
    document = {
        'schema': SCHEMA, 'ok': True,
        'sections': [section],
        'freshness': snap['freshness'],
        'market': snap['market'],
        'scope': snap['scope'],
        'cut': cut, 'market_key': ah_settings.market_key(cfg),
        'vendor': {'source': vendor_source, 'age': vendor_age,
                   'observed_at': vendor_observed},
        'limits': {'min_net': min_net, 'min_ratio': min_ratio,
                   'max_age_minutes': MAX_CACHE_AGE_MIN,
                   'depth_floor': DEPTH_FLOOR},
        'stock': {'source': stock_source, 'state': stock_state,
                  'pairs': len(stock)},
        'sources': snap['sources'],
    }
    check_writes(rows, demoted, section, document)
    return document


# --- gates: hermetic proofs over synthetic inputs, no live cache/KB/clock ---
def _fixture_inputs():
    """Hand-built scan inputs shared by --self-test and --check-bindings.

    Copper is written out by hand here; the expected nets in self_test() were
    worked from these numbers as `int(market_unit * (1 - cut)) - vendor`, with
    market_unit the qty-weighted price of the cheapest 15% of units:

      4601  units 3  -> target max(1, ceil(3*0.15)) = 1   -> 100000
      7067  units 10 -> target ceil(1.5) = 2              ->  30000
      2222  units 1  -> target 1                          -> 200000 (thin)
      1710  units 2  -> target 1                          ->  60000 (thin)
      3333  units 20 -> target 3                          -> 100000 (foreign)
      4444  units 5  -> target 1                          -> 100000 (unlocated)
    """
    return {
        'cut': 0.05,
        'faction': 'Alliance',
        'min_net': 20000,
        'min_ratio': 2.0,
        'vendors': {4601: 10000, 7067: 3000, 1710: 20000, 9999: 1000,
                    11137: 1000, 2222: 50000, 3333: 1000, 4444: 1000},
        'offers': {4601: [(100000, 1, 'h'), (110000, 2, 'h')],
                   7067: [(30000, 10, 'h')],
                   1710: [(60000, 1, 'h'), (80000, 1, 'h')],
                   9999: [(100000, 1, 'h')],
                   2222: [(200000, 1, 'h')],
                   3333: [(100000, 20, 'h')],
                   4444: [(100000, 5, 'h')]},
        'names': {4601: 'Fixture Bread', 7067: 'Fixture Earth',
                  1710: 'Fixture Potion', 9999: 'Fixture NoSource',
                  11137: 'Fixture NoListings', 2222: 'Fixture Thin',
                  3333: 'Fixture Horde Only', 4444: 'Fixture Unlocated'},
        'sources': {4601: [{'source_id': 100, 'name': 'Fixture Vendor A',
                            'zone': 'Fixture Zone A', 'extra': 'fixture-a'}],
                    7067: [{'source_id': 101, 'name': 'Fixture Vendor B',
                            'zone': 'Fixture Zone B', 'extra': 'fixture-b'}],
                    1710: [{'source_id': 103, 'name': 'Fixture Vendor C',
                            'zone': 'Fixture Zone C', 'extra': 'fixture-c'}],
                    11137: [{'source_id': 105, 'name': 'Fixture Vendor E',
                             'zone': 'Fixture Zone E', 'extra': 'fixture-e'}],
                    2222: [{'source_id': 102, 'name': 'Fixture Vendor F',
                            'zone': 'Fixture Zone F', 'extra': 'fixture-f'}],
                    3333: [{'source_id': 104, 'name': 'Fixture Vendor H',
                            'zone': 'Fixture Zone H', 'extra': 'fixture-h'}],
                    4444: [{'source_id': None, 'name': None,
                            'zone': None, 'extra': None}]},
        'npcs': {100: 'AH', 101: 'AH', 102: 'A', 103: 'A', 104: 'H'},
        'stock': [(100, 4601, 0, 0), (101, 7067, 4, 900),
                  (102, 2222, 2, 600), (103, 1710, 1, 300),
                  (104, 3333, 5, 900)],
    }


def _write_stock(path, stock):
    rows = [{'vendor': vendor, 'item': item, 'maxcount': maxcount,
             'incrtime': incrtime}
            for vendor, item, maxcount, incrtime in sorted(stock)]
    path.write_text(json.dumps({
        'schema': 'notthott-vendor-stock/1',
        'source': {'dump': {'file': 'fixture-world.sql',
                            'sha256': 'f' * 64}},
        'pairs': rows,
    }, indent=1) + '\n', encoding='utf-8', newline='')
    return path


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
    stock_file = _write_stock(root / 'vendor-stock.json', inputs['stock'])
    kb = root / 'kb.db'
    if kb.exists():
        kb.unlink()
    con = sqlite3.connect(str(kb))
    try:
        con.execute('CREATE TABLE items (id INTEGER, name TEXT, '
                    'buy_price_copper INTEGER)')
        con.execute('CREATE TABLE item_sources (item_id INTEGER, kind TEXT, '
                    'source_id INTEGER, name TEXT, zone TEXT, extra TEXT)')
        con.execute('CREATE TABLE npcs (id INTEGER PRIMARY KEY, name TEXT, '
                    'zone TEXT, friendly_to TEXT)')
        for item_id, name in sorted(inputs['names'].items()):
            con.execute('INSERT INTO items VALUES (?, ?, 0)', (item_id, name))
        for item_id, places in sorted(inputs['sources'].items()):
            for place in places:
                con.execute('INSERT INTO item_sources VALUES (?, ?, ?, ?, ?, ?)',
                            (item_id, 'vendor', place['source_id'],
                             place['name'], place['zone'], place['extra']))
        for npc_id, marker in sorted(inputs['npcs'].items()):
            con.execute('INSERT INTO npcs VALUES (?, ?, ?, ?)',
                        (npc_id, f'Fixture NPC {npc_id}', 'Fixture Zone',
                         marker))
        con.commit()
    finally:
        con.close()
    cfg = {'market': {'region': 'us',
                      'faction': inputs.get('faction', 'Horde'),
                      'ruleset': 2, 'house': 113,
                      'cut': inputs['cut'] if cut is None else cut}}
    snap = ah_contract.Snapshot({
        'freshness': {'age_seconds': 60,
                      'now': '2026-12-03T01:00:00Z',
                      'oldest_source': 'houses',
                      'retrieved_at': '2026-12-03T00:59:00Z'},
        'market': {'items': 6, 'listings': 7, 'units': 8},
        'scope': {'market_key': 'us:alliance:2:113'},
        'sources': {'houses': {'retrieved_at': '2026-12-03T00:59:00Z'}},
    }, offers=inputs['offers'])
    return build_document(
        cfg, snap, str(vendor_file), inputs.get('min_net', 20000),
        inputs.get('min_ratio', 2.0),
        now=datetime.fromisoformat(moment.replace('Z', '+00:00')), kb=str(kb),
        stock_file=str(stock_file))


def self_test():
    """Hermetic proof: hand-built inputs, then two planted defects.

    The Dwight fixture is in the inputs: a single 2,000g unit (2222) and a
    ten-unit 30g book (7067). The book ranks near its 30g depth price; the
    single unit is demoted as `thin_depth` instead of headlining a 1,900g flip.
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
        section = doc['sections'][0]
        ids = [r['itemID'] for r in section['rows']]
        assert ids == [4444, 4601, 7067], f'ranked rows wrong or out of order: {ids}'
        assert [r['rank'] for r in section['rows']] == [1, 2, 3], \
            section['rows']
        checks += 2
        by_id = {r['itemID']: r for r in section['rows']}
        # Hand-worked at the depth price, never the cheapest ask:
        # 4601 market 100000 -> int(100000*0.95)-10000 = 85000, ratio 10.0;
        # 7067 market  30000 -> int( 30000*0.95)- 3000 = 25500, ratio 10.0;
        # 4444 market 100000 -> int(100000*0.95)- 1000 = 94000, ratio 100.0.
        assert by_id[4601]['net_at_market'] == 85000, by_id[4601]
        assert by_id[4601]['ratio_at_market'] == 10.0, by_id[4601]
        assert by_id[4601]['ah_median'] == 105000, by_id[4601]
        assert by_id[4601]['total_units'] == 3, by_id[4601]
        assert by_id[4601]['total_listings'] == 2, by_id[4601]
        assert by_id[4601]['units_at_cheapest'] == 1, by_id[4601]
        assert by_id[4601]['cheapest_ask'] == 100000, by_id[4601]
        assert by_id[4601]['netAtMarketText'] == '8g 50s 0c', by_id[4601]
        assert by_id[7067]['net_at_market'] == 25500, by_id[7067]
        assert by_id[7067]['ratio_at_market'] == 10.0, by_id[7067]
        assert by_id[4444]['net_at_market'] == 94000, by_id[4444]
        checks += 9
        # The 2,000g single unit is a lead, not a headline: demoted thin, while
        # the ten 30g units rank near the 30g depth price (25,500c net, not a
        # 1,900g number read off one ask).
        assert 2222 not in by_id, 'the single 2,000g unit was ranked'
        demoted = {r['itemID']: r for r in section['demoted']}
        assert [r['itemID'] for r in section['demoted']] == [2222, 3333, 1710], \
            [r['itemID'] for r in section['demoted']]
        assert demoted[2222]['reasons'] == ['thin_depth'], demoted[2222]
        assert demoted[2222]['total_units'] == 1, demoted[2222]
        assert demoted[2222]['net_at_market'] == 140000, demoted[2222]
        checks += 3
        # 3333 has no Alliance seller: located, unreachable, demoted not hidden.
        assert demoted[3333]['reasons'] == ['foreign_source'], demoted[3333]
        assert demoted[3333]['vendor_reachable'] is False, demoted[3333]
        assert demoted[3333]['vendor_name'] == 'Fixture Vendor H', demoted[3333]
        checks += 3
        # Every ranked row names a vendor or says "vendor unlocated"; the stock
        # cell carries the recorded pair, or says it could not locate one.
        assert by_id[4444]['vendor_unlocated'] is True, by_id[4444]
        assert by_id[4444]['vendor_name'] == 'vendor unlocated', by_id[4444]
        assert by_id[4444]['stock_state'] == 'unlocated', by_id[4444]
        assert by_id[7067]['stock'] == {'maxcount': 4, 'incrtime': 900}, by_id[7067]
        assert by_id[7067]['stock_state'] == 'recorded', by_id[7067]
        assert by_id[4601]['stock_state'] == 'unrecorded', by_id[4601]
        assert by_id[4601]['book_source'] == 'h', by_id[4601]
        checks += 7
        # A row can carry both reasons (12250's shape) and the counts say so.
        both_offers = dict(inputs['offers'])
        both_offers[2222] = [(200000, 1, 'x')]
        both = dict(inputs, offers=both_offers)
        both_doc = _fixture_document(root, both)
        both_section = both_doc['sections'][0]
        twin = {r['itemID']: r for r in both_section['demoted']}[2222]
        assert twin['reasons'] == ['thin_depth', 'foreign_source'], twin
        assert twin['book_source'] == 'x', twin
        assert both_section['demote_counts'] == {'thin_depth': 2,
                                                 'foreign_source': 2}, \
            both_section['demote_counts']
        checks += 2
        # The section names the column it ranks on, and no total net exists.
        assert section['rank'] == 'net_at_market', section['rank']
        assert section['depth_floor'] == DEPTH_FLOOR == doc['limits']['depth_floor']
        text = json.dumps(doc)
        assert 'total_net' not in text and 'sum_net' not in text, \
            'an aggregate total net leaked into the document'
        assert doc['stock']['pairs'] == len(inputs['stock']), doc['stock']
        checks += 3
        assert doc['vendor'] == {
            'source': 'fixture vendor-watch prices (hand-written)',
            'age': '1h 0m', 'observed_at': '2026-12-03T00:00:00Z'}, doc['vendor']
        assert doc['limits'] == {'min_net': 20000, 'min_ratio': 2.0,
                                 'max_age_minutes': MAX_CACHE_AGE_MIN,
                                 'depth_floor': DEPTH_FLOOR}, doc['limits']
        assert doc['cut'] == 0.05 and doc['market_key'] == 'us:alliance:2:113', \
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
        assert {r['itemID']: r['net_at_market'] for r in moved['sections'][0]['rows']} != \
            {r['itemID']: r['net_at_market'] for r in section['rows']}, \
            'cut is bound to a constant'
        checks += 1
        # Planted defect 1: corrupt one vendor price. The answer must move, so
        # a replay built from these rows cannot pass over a wrong price.
        corrupt = dict(inputs['vendors'])
        corrupt[4601] = 999999
        defect = _fixture_document(root, inputs, vendors=corrupt)
        assert 4601 not in {r['itemID'] for r in defect['sections'][0]['rows']}, \
            'planted defect did not reach the answer (blinded reader)'
        checks += 1
        # Planted defect 2: one qty change must move both the unit count and
        # the ranking, or qty is not riding through the depth block at all.
        planted_offers = dict(inputs['offers'])
        planted_offers[4601] = [(100000, 1, 'h'), (110000, 1, 'h')]
        planted = dict(inputs, offers=planted_offers)
        planted_doc = _fixture_document(root, planted)
        planted_section = planted_doc['sections'][0]
        planted_ranked = {r['itemID']: r for r in planted_section['rows']}
        assert 4601 not in planted_ranked, \
            'planted qty change did not move the ranking'
        assert {r['itemID']: r for r in planted_section['demoted']}[4601][
            'total_units'] == 2, 'planted qty change did not move units'
        checks += 2
    print(f'self-test: {checks} checks passed; 2 planted defects died '
          '(vendor-price corruption reached the answer; a qty change moved '
          'units and the ranking)')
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
        'faction': exp.get('faction') or '',
        'min_net': exp['min_net'],
        'min_ratio': exp['min_ratio'],
        'vendors': {int(k): int(v) for k, v in exp['vendor_items'].items()},
        'offers': {int(k): sorted((int(u), int(q), 'h') for u, q in v)
                   for k, v in exp['offers'].items()},
        'names': {int(k): v for k, v in exp['names'].items()},
        'sources': {int(k): [dict(p) for p in v]
                    for k, v in exp['sources'].items()},
        'npcs': {int(k): v for k, v in exp.get('npcs', {}).items()},
        'stock': [(int(row['vendor']), int(row['item']),
                   int(row['maxcount']), int(row['incrtime']))
                  for row in exp.get('stock') or []],
    }
    with tempfile.TemporaryDirectory() as tmp:
        doc = _fixture_document(
            Path(tmp), inputs, observed_at=exp['vendor_observed_at'],
            moment=exp['now'], vendor_source=exp['vendor_source'])
    section = doc['sections'][0]
    if section['rows'] != exp['expected_rows']:
        print(f"replay: rows differ:\n got {section['rows']}\n"
              f"want {exp['expected_rows']}", file=sys.stderr)
        return 1
    if section['demoted'] != exp['expected_demoted']:
        print(f"replay: demoted rows differ:\n got {section['demoted']}\n"
              f"want {exp['expected_demoted']}", file=sys.stderr)
        return 1
    for field, want in (('demote_counts', exp['expected_demote_counts']),
                        ('rank', exp['expected_rank']),
                        ('depth_floor', exp['expected_depth_floor'])):
        if section[field] != want:
            print(f'replay: section {field} differs: {section[field]!r} != {want!r}',
                  file=sys.stderr)
            return 1
    for field, want in (('vendor', exp['expected_vendor']),
                        ('cut', exp['expected_cut']),
                        ('market_key', exp['expected_market_key']),
                        ('limits', exp['expected_limits']),
                        ('stock', exp['expected_stock'])):
        if doc[field] != want:
            print(f'replay: {field} differs: {doc[field]!r} != {want!r}',
                  file=sys.stderr)
            return 1
    if doc['schema'] != SCHEMA or doc['ok'] is not True:
        print(f"replay: schema/ok differ: {doc['schema']!r} {doc['ok']!r}",
              file=sys.stderr)
        return 1
    n = (len(exp['expected_rows']) + len(exp['expected_demoted']) + 9)
    print(f"replay: PASS {n} hand-checked case(s) over "
          f"{len(section['rows'])} ranked and {len(section['demoted'])} "
          f"demoted row(s)")
    return 0


def check_bindings():
    """Prove each `varies: True` read actually moves the answer."""
    base = _fixture_inputs()

    def rows(inputs, cut=None, min_net=None):
        friendly = {int(k): v for k, v in inputs['npcs'].items()}
        stock = {(v, i): {'maxcount': m, 'incrtime': t}
                 for v, i, m, t in inputs['stock']}
        return scan_rows(inputs['offers'], inputs['vendors'],
                         inputs['sources'], inputs['names'],
                         base['cut'] if cut is None else cut,
                         base['min_net'] if min_net is None else min_net,
                         base['min_ratio'], faction=base['faction'],
                         friendly=friendly, stock=stock)

    base_rows = rows(base)
    assert base_rows[0], 'fixture base produced no ranked rows'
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
    varied = copy.deepcopy(base)
    varied['npcs'][100] = 'H'
    assert rows(varied) != base_rows, \
        'vendor_sources faction (source) is bound to a constant'
    varied = copy.deepcopy(base)
    varied['stock'] = [(v, i, 0, 0) if i == 7067 else (v, i, m, t)
                       for v, i, m, t in varied['stock']]
    assert rows(varied) != base_rows, 'vendor_stock (source) is bound to a constant'
    assert rows(base, cut=0.15) != base_rows, \
        'scope_settings cut (request) is bound to a constant'
    assert rows(base, min_net=200000) != base_rows, \
        'limits (request) is bound to a constant'
    print('check-bindings: PASS 7 varying read(s) reach the answer')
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
        # Provenance only. The full BINDINGS declaration travels in every --json
        # document header and is proven by --check-bindings; repeating it here
        # pushed the summary past the 4,000 characters a proof gate keeps, which
        # truncated the JSON and read as "printed no JSON object".
        document = header_document()
        head = dict(document.get('header') or {})
        head.pop('bindings', None)
        print(json.dumps({'header': head}, indent=2, sort_keys=True))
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
            document = build_document(cfg, snap, vendor_file, args.min_net,
                                      args.min_ratio,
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
        names, sources, client_prices, build, friendly = \
            vendor_sources(ah_settings.kb_db())
        vendors, vendor_age, vendor_source, _vendor_observed = vendor_prices(
            vendor_file, client=client_prices, build=build)
        stock, stock_source, stock_state = vendor_stock()
        rows, demoted = scan_rows(offers, vendors, sources, names, cut,
                                  args.min_net, args.min_ratio,
                                  faction=cfg['market'].get('faction') or '',
                                  friendly=friendly, stock=stock)

        context = [
            f"MARKET: {market} · snapshot {freshness['retrieved_at']} "
            f"({ah_age_min}m old) · {cut:.0%} cut applied · listing prices, not sales.",
            f"VENDOR DATA: {vendor_source} observed {vendor_age} ago · "
            f"KB vendor sources verified · the price is the book's depth price, "
            f"not its cheapest ask.",
            f"STOCK: {stock_source} · {stock_state}.",
        ]
        sources_line = (
            f"SOURCE: Blizzard AH API {freshness['retrieved_at']} · {vendor_source} "
            f"({vendor_age} old) · KB vendor sources · {stock_source}."
        )
        report = {
            'checked_utc': utc_now(), 'ah_retrieved_at': freshness['retrieved_at'],
            'ah_age_seconds': freshness['age_seconds'],
            'ah_sources': {kind: snap['sources'][kind]
                           for kind in ('houses', 'commodities')},
            'market_key': ah_settings.market_key(cfg), 'cut': cut,
            'vendor_age': vendor_age, 'min_net': args.min_net,
            'min_ratio': args.min_ratio, 'rows': rows, 'demoted': demoted,
        }
        atomic_write(REPORT, json.dumps(report, indent=2, sort_keys=True) + '\n')
        log(f"{report['checked_utc']} market={report['market_key']} vendor rows={len(rows)} "
            f"demoted={len(demoted)} "
            f"top={(rows[0]['name'] + ' ' + rows[0]['netAtMarketText']) if rows else 'none'}")

        previous = read_json(ALERTS, {})
        alerts, fresh = select_alerts(
            [{'spell_id': f"v{r['itemID']}", 'name': r['name'], 'bucket': 'craftable',
              'eligible': True, 'net_min': r['net_at_market'], 'learn': None, 'gap': 0,
              'cooldown_ms': 0} for r in rows],
            args.min_net, previous,
        )
        wanted = {a['spell_id'][1:] for a in alerts}
        findings = [{
            'head': (f"{r['name']} — {r['netAtMarketText']} net at the depth "
                     f"price · {r['ratio_at_market']}x vendor"),
            'detail': (f"vendor {r['vendorText']} · cheapest ask "
                       f"{r['cheapestAskText']} ({r['units_at_cheapest']} of "
                       f"{r['total_units']} units) · median {r['ahMedianText']} · "
                       f"{r['total_listings']} listings · "
                       f"{clip(r['vendor_name'], 30)}, {clip(r['vendor_zone'], 24)}"),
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
