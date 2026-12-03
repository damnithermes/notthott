#!/usr/bin/env python3
"""Pure-Blizzard AH min-vs-median scan (house 111, no TSM prices).

Requires the local SQLite AH cache written by wow_ah_sync.py. Prints ranked
underpriced listings where the cheapest listing is <= ratio * median and the
resale net after the 5% AH cut clears the minimum. Names come from the KB.
"""
import sqlite3
# wow-db namespace resolver
import sys as _sys
_sys.path.insert(0, '/home/ian/wow-forever/wow-sync/databases/recipes/wow-forever-db')
import db_paths as _db_paths
import statistics
from collections import defaultdict

CACHE = _db_paths.AH_DB
MIN_LISTINGS = 5
MAX_RATIO = 0.60  # cheapest listing at most 60% of the median
MIN_NET = 10000   # 1g after the 5% AH cut

con = sqlite3.connect(f'file:{CACHE}?mode=ro', uri=True)
rows = defaultdict(list)
sources = {}
for item_id, price, qty, source in con.execute('SELECT item_id, unit_price, qty, source FROM ah_listings'):
    rows[str(item_id)].append(price)
    sources[str(item_id)] = source
meta = dict(con.execute('SELECT key, value FROM meta').fetchall())
con.close()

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
    net_after_cut = int(median * 0.95) - low
    if net_after_cut < MIN_NET:
        continue
    out.append({
        'itemID': int(item), 'source': sources[item],
        'low': low, 'median': median, 'listings': len(prices),
        'ratio': round(ratio, 3), 'net_after_5pct': net_after_cut,
    })
out.sort(key=lambda r: -r['net_after_5pct'])

def money(c):
    return f'{c // 10000}g {(c % 10000) // 100}s {c % 100}c'

names = {}
try:
    con = sqlite3.connect(f'file:{_db_paths.KB_DB}?mode=ro', uri=True)
    ids = [str(r['itemID']) for r in out[:25]]
    names = {str(i): n for i, n in con.execute(
        f"SELECT id, name FROM items WHERE id IN ({','.join(ids)})"
    ) if n}
    con.close()
except Exception:
    pass

for r in out[:25]:
    print(f"{r['itemID']:7d} {str(names.get(str(r['itemID']), r['itemID']))[:38]:38s} "
          f"low={money(r['low']):>12s} median={money(r['median']):>12s} "
          f"ratio={r['ratio']:.2f} n={r['listings']:4d} net={money(r['net_after_5pct']):>12s} src={r['source']}")
print('MATCHES', len(out), 'AH', meta.get('retrieved_at'))