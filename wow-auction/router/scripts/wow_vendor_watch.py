#!/usr/bin/env python3
"""No-agent watcher for large vendor-buy / AH-sell flips for the configured player.

Reads the current-state SQLite AH cache, TSM SavedVariables vendor prices, and
the KB vendor-source table. Prints an executive brief only for new large wins.
Scope (market label, cut, player) comes from ah_settings.py; nothing here names
a player, house or cut.

Usage:
  python3 wow_vendor_watch.py --force          # the brief, without alert state
  python3 wow_vendor_watch.py --json           # the watch document on stdout
  python3 wow_vendor_watch.py --json --vendor-json PATH

`--json` prints `wow-auction-vendor-watch/1` and writes nothing: no report, no
log, no alert state. It is the mode the site dispatches, because a request must
leave the host unchanged. `--vendor-json` (or `$WOW_AUCTION_VENDOR_JSON`) names
vendor prices as `{"schema": ..., "source": ..., "observed_at": ...,
"items": {"<item id>": <copper>}}`; without it the TSM SavedVariables are read
by the in-repo `tsm_vendor.py` reader — the site JSON path needs no HUD skill
scripts. An undated price file refuses `vendor_undated`: a price with no age is
not a price. Refusals are `{"ok": false, "refused": ...}` with exit 3. The
brief mode's executive formatting still comes from the HUD skill scripts,
lazy-imported there only.
"""
import argparse
import json
import os
import sqlite3
import statistics
import sys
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
# This watcher wants a fresher book than the contract's default: refuse rather
# than report a stale flip.
MAX_CACHE_AGE_MIN = 25
SCHEMA = 'wow-auction-vendor-watch/1'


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


def vendor_prices(path=None, now=None):
    """(prices, age text, source label, observed stamp), from TSM or a price file.

    The file form exists so the site can be gated without a game client: it is
    the same shape the TSM reader produces, plus the `observed_at` the SavedVars
    mtime supplies implicitly. A file that does not date its prices refuses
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
    prices, stamp = tsm_vendor.read_vendor_prices()
    return (prices, age_text(stamp, now), 'TSM SavedVariables',
            stamp.isoformat(timespec='seconds'))


def vendor_sources(kb):
    """(item names, item id -> vendor source rows) from the read-only KB."""
    con = sqlite3.connect(f'file:{kb}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        names = {r['id']: r['name'] for r in con.execute('SELECT id,name FROM items')}
        sources = {}
        for row in con.execute(
                "SELECT item_id,name,zone,extra FROM item_sources WHERE kind='vendor'"):
            sources.setdefault(row['item_id'], []).append(
                {'name': row['name'], 'zone': row['zone'], 'extra': row['extra']})
    finally:
        con.close()
    return names, sources


def scan_rows(offers, vendors, sources, names, cut, min_net, min_ratio):
    """The same filter the brief uses, split out so the JSON mode shares it."""
    rows = []
    for item_id, vendor in vendors.items():
        where = sources.get(item_id)
        if not where:
            continue
        listings = offers.get(item_id, [])
        if not listings:
            continue
        units = [unit for unit, _qty, _source in listings]
        ah_min = units[0]
        net = int(ah_min * (1 - cut)) - vendor
        ratio = ah_min / vendor if vendor else 0
        if net < min_net or ratio < min_ratio:
            continue
        place = where[0]
        rows.append({
            'itemID': item_id, 'name': names.get(item_id, str(item_id)),
            'vendor': vendor, 'vendorText': ah_money.format_copper(vendor),
            'ah_min': ah_min, 'ahMinText': ah_money.format_copper(ah_min),
            'ah_median': int(statistics.median(units)),
            'ahMedianText': ah_money.format_copper(int(statistics.median(units))),
            'net': net, 'netText': ah_money.format_copper(net), 'ratio': round(ratio, 2),
            'listings': len(units), 'vendor_name': place['name'],
            'zone': place['zone'], 'extra': place['extra'],
        })
    rows.sort(key=lambda r: r['net'], reverse=True)
    return rows


def build_document(cfg, snap, vendor_file, min_net, min_ratio, now=None,
                   kb=None):
    """The watch's own document: rows, the vendor's provenance, and the floor.

    `limits` is the filter as applied, and `absent.check` reads it: a page that
    rendered flips without the net, ratio and age bound would be quoting a
    screen whose threshold it never showed. The three numbers come from the
    arguments and the module's constant — never from a renderer's default.
    """
    cut = cfg['market']['cut']
    vendors, vendor_age, vendor_source, vendor_observed = \
        vendor_prices(vendor_file, now=now)
    names, sources = vendor_sources(kb or ah_settings.kb_db())
    rows = scan_rows(snap.offers, vendors, sources, names, cut,
                     min_net, min_ratio)
    return {
        'schema': SCHEMA, 'ok': True,
        'rows': rows,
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
                         '$WOW_AUCTION_VENDOR_JSON, else TSM SavedVariables)')
    args = ap.parse_args()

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
        vendors, vendor_age, _vendor_source, _vendor_observed = vendor_prices(vendor_file)
        names, sources = vendor_sources(ah_settings.kb_db())
        rows = scan_rows(offers, vendors, sources, names, cut,
                         args.min_net, args.min_ratio)

        context = [
            f"MARKET: {market} · snapshot {freshness['retrieved_at']} "
            f"({ah_age_min}m old) · {cut:.0%} cut applied · listing prices, not sales.",
            f"VENDOR DATA: TSM SavedVariables observed {vendor_age} ago · "
            f"KB vendor sources verified · finite vendor stock.",
        ]
        sources_line = (
            f"SOURCE: Blizzard AH API {freshness['retrieved_at']} · TSM vendorItems "
            f"(SavedVariables, {vendor_age} old) · KB vendor sources."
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
