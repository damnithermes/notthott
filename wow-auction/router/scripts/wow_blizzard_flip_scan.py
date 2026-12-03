#!/usr/bin/env python3
"""Pure-Blizzard AH min-vs-median scan (no TSM prices).

Requires the local SQLite AH cache written by wow_ah_sync.py. Prints ranked
underpriced listings where the cheapest listing is <= ratio * median and the
resale net after the configured AH cut clears the minimum. Names come from the
KB. The market label and cut come from ah_settings.py; the cache is refused
when it was written for a different market scope.
"""
import argparse
import sqlite3
import statistics
import sys
from collections import defaultdict

import ah_settings

MIN_LISTINGS = 5
MAX_RATIO = 0.60  # cheapest listing at most 60% of the median
MIN_NET = 10000   # 1g after the AH cut


def money(c):
    return f'{c // 10000}g {(c % 10000) // 100}s {c % 100}c'


def scan(cfg):
    cut = cfg['market']['cut']
    cache = ah_settings.ah_db()
    con = sqlite3.connect(f'file:{cache}?mode=ro', uri=True)
    try:
        rows = defaultdict(list)
        sources = {}
        for item_id, price, qty, source in con.execute(
                'SELECT item_id, unit_price, qty, source FROM ah_listings'):
            rows[str(item_id)].append(price)
            sources[str(item_id)] = source
        meta = dict(con.execute('SELECT key, value FROM meta').fetchall())
    finally:
        con.close()

    cached_key = meta.get('market_key')
    if cached_key and cached_key != ah_settings.market_key(cfg):
        raise ah_settings.Refusal(
            'market_mismatch',
            f'AH cache holds {cached_key}, scope resolves to '
            f'{ah_settings.market_key(cfg)}; re-run wow_ah_sync.py for this scope')

    out = []
    for item, prices in rows.items():
        if len(prices) < MIN_LISTINGS:
            continue
        prices.sort()
        low = prices[0]
        median = int(statistics.median(prices))
        if low < 100 or median < 100 or low > median:
            continue
        ratio = low / median
        if ratio > MAX_RATIO:
            continue
        net_after_cut = int(median * (1 - cut)) - low
        if net_after_cut < MIN_NET:
            continue
        out.append({
            'itemID': int(item), 'source': sources[item],
            'low': low, 'median': median, 'listings': len(prices),
            'ratio': round(ratio, 3), 'net_after_cut': net_after_cut,
        })
    out.sort(key=lambda r: -r['net_after_cut'])

    names = {}
    try:
        con = sqlite3.connect(f'file:{ah_settings.kb_db()}?mode=ro', uri=True)
        ids = [str(r['itemID']) for r in out[:25]]
        names = {str(i): n for i, n in con.execute(
            f"SELECT id, name FROM items WHERE id IN ({','.join(ids)})"
        ) if n}
        con.close()
    except Exception:  # noqa: BLE001 - names are decoration, not the scan
        pass
    return out, names, meta


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "wow_blizzard_flip_scan").splitlines()[0])
    ah_settings.add_arguments(parser)
    args = parser.parse_args(argv)
    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(f'REFUSED {exc.code}: {exc.detail}')
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0
    try:
        out, names, meta = scan(cfg)
    except ah_settings.Refusal as exc:
        print(f'REFUSED {exc.code}: {exc.detail}')
        return 3

    for r in out[:25]:
        print(f"{r['itemID']:7d} {str(names.get(str(r['itemID']), r['itemID']))[:38]:38s} "
              f"low={money(r['low']):>12s} median={money(r['median']):>12s} "
              f"ratio={r['ratio']:.2f} n={r['listings']:4d} "
              f"net={money(r['net_after_cut']):>12s} src={r['source']}")
    print('MATCHES', len(out), ah_settings.label(cfg), 'AH', meta.get('retrieved_at'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
