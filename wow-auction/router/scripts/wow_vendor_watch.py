#!/usr/bin/env python3
"""No-agent watcher for large vendor-buy / AH-sell flips for the configured player.

Reads the current-state SQLite AH cache, TSM SavedVariables vendor prices, and
the KB vendor-source table. Prints an executive brief only for new large wins.
Scope (market label, cut, player) comes from ah_settings.py; nothing here names
a player, house or cut.
"""
import argparse
import json
import os
import re
import sqlite3
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ah_contract
import ah_settings

for extra in (str(ah_settings.tools_dir()), str(Path.home() / ".hermes/scripts")):
    if extra not in sys.path:
        sys.path.insert(0, extra)

import all_recipe_flips as af  # noqa: E402 - neighbour in this module, money() only

DEPS_ERROR = None
try:
    import tsm_query  # noqa: E402
    from brief_format import clip, render_brief  # noqa: E402
    from wow_craft_watch import atomic_write, read_json, select_alerts  # noqa: E402
except ImportError as exc:  # the HUD skill scripts moved; refuse by name, never a traceback
    DEPS_ERROR = str(exc)

STATE = Path(os.environ.get("WOW_AUCTION_STATE") or Path.home() / ".hermes/scripts/state")
REPORT = STATE / 'wow-vendor-watch.json'
ALERTS = STATE / 'wow-vendor-watch-alerts.json'
LOG = STATE / 'wow-vendor-watch.log'
MIN_NET = 5 * 10000    # 5g
MIN_RATIO = 2.0
# This watcher wants a fresher book than the contract's default: refuse rather
# than report a stale flip.
MAX_CACHE_AGE_MIN = 25


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def log(line):
    STATE.mkdir(parents=True, exist_ok=True)
    with LOG.open('a', encoding='utf-8') as handle:
        handle.write(line + '\n')


def age_text(stamp):
    seconds = max(0, int((datetime.now(timezone.utc) - stamp).total_seconds()))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    if days:
        return f'{days}d {hours}h'
    if hours:
        return f'{hours}h {rem // 60}m'
    return f'{rem // 60}m'


def vendor_prices():
    text = tsm_query.read_text(tsm_query.TSM_LUA)
    body = tsm_query.block(text, 'g@ @internalData@vendorItems')
    out = {}
    for match in re.finditer(r'\["i:(\d+)"\] = (-?[0-9.]+)', body):
        price = int(float(match.group(2)))
        if price > 0:
            out[int(match.group(1))] = price
    if not out:
        raise ah_settings.Refusal(
            'tsm_empty', 'no TSM vendorItems prices in SavedVariables')
    return out, age_text(datetime.fromtimestamp(tsm_query.TSM_LUA.stat().st_mtime, timezone.utc))


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "wow_vendor_watch").splitlines()[0])
    ah_settings.add_arguments(ap)
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--min-net', type=int, default=MIN_NET)
    ap.add_argument('--min-ratio', type=float, default=MIN_RATIO)
    args = ap.parse_args()

    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(json.dumps({'ok': False, 'refused': exc.code, 'detail': exc.detail}, indent=2))
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0
    if DEPS_ERROR:
        print(json.dumps({'ok': False, 'refused': 'missing_dependency',
                          'detail': f'vendor watch needs the HUD skill scripts: {DEPS_ERROR}'},
                         indent=2))
        return 3
    cut = cfg['market']['cut']
    market = ah_settings.label(cfg)

    try:
        snap = ah_contract.read(cfg, max_age_minutes=MAX_CACHE_AGE_MIN, with_offers=True)
        offers = snap.offers
        freshness = snap['freshness']
        ah_age_min = freshness['age_seconds'] // 60
        vendors, vendor_age = vendor_prices()

        kb = ah_settings.kb_db()
        con = sqlite3.connect(f'file:{kb}?mode=ro', uri=True)
        con.row_factory = sqlite3.Row
        names = {r['id']: r['name'] for r in con.execute('SELECT id,name FROM items')}
        sources = {}
        for row in con.execute("SELECT item_id,name,zone,extra FROM item_sources WHERE kind='vendor'"):
            sources.setdefault(row['item_id'], []).append(
                {'name': row['name'], 'zone': row['zone'], 'extra': row['extra']})
        con.close()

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
            if net < args.min_net or ratio < args.min_ratio:
                continue
            place = where[0]
            rows.append({
                'itemID': item_id, 'name': names.get(item_id, str(item_id)),
                'vendor': vendor, 'vendorText': af.money(vendor),
                'ah_min': ah_min, 'ahMinText': af.money(ah_min),
                'ah_median': int(statistics.median(units)),
                'ahMedianText': af.money(int(statistics.median(units))),
                'net': net, 'netText': af.money(net), 'ratio': round(ratio, 2),
                'listings': len(units), 'vendor_name': place['name'],
                'zone': place['zone'], 'extra': place['extra'],
            })
        rows.sort(key=lambda r: r['net'], reverse=True)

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
