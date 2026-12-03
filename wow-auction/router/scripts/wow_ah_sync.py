#!/usr/bin/env python3
"""No-agent cron job: replace the current-state AH SQLite cache from Blizzard.

Fetches house 111 auctions and commodities plus Douglas's profession state,
then swaps all of it into one transaction. Prints nothing on success; a
failure goes to stderr and exits non-zero so the cron failure path notifies.

State: /home/ian/.hermes/scripts/state/wow-ah-sync.log
Cache: /home/ian/wow-forever/wow-sync/databases/recipes/recipe-db/vendor/ah_cache.db
"""
import hashlib
# wow-db namespace resolver
import sys as _sys
_sys.path.insert(0, '/home/ian/wow-forever/wow-sync/databases/recipes/wow-forever-db')
import db_paths as _db_paths
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/home/ian/wow-forever/wow-sync/databases/recipes/recipe-db')
sys.path.insert(0, str(ROOT))
import ah_store  # noqa: E402
import blizzard_forever as bf  # noqa: E402

STATE = Path('/home/ian/.hermes/scripts/state')
LOG = STATE / 'wow-ah-sync.log'
CHARACTER = 'douglas-falcon'
HOUSE = 111
RULESET = 2


def utc_stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def api(token, path, namespace):
    try:
        return bf.call(token, path, namespace)
    except SystemExit as exc:
        raise RuntimeError(f'Blizzard API call failed: {exc}') from exc


def rows_for(kind, doc):
    out = []
    for auction in (doc.get('data', {}).get('auctions') or doc.get('auctions') or []):
        try:
            item_id = int(auction['item']['id'])
            qty = max(1, int(float(auction.get('quantity') or 1)))
            raw = auction.get('unit_price') if kind == 'commodities' else auction.get('buyout')
            unit = float(raw or 0) / qty if kind == 'houses' else float(raw or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if unit > 0:
            out.append((item_id, int(round(unit)), qty, kind[0]))
    return out


def main():
    cid, secret = bf.credentials()
    if not (cid and secret):
        raise RuntimeError('no Blizzard credentials in environment')
    token = bf.token(cid, secret)

    endpoints = {
        'houses': f'/data/wow/ruleset/{RULESET}/auctions/{HOUSE}',
        'commodities': f'/data/wow/ruleset/{RULESET}/auctions/{HOUSE}/commodities',
    }
    docs, urls, rows = {}, {}, []
    for kind, path in endpoints.items():
        docs[kind], urls[kind] = api(token, path, 'dynamic')
        batch = rows_for(kind, docs[kind])
        rows.extend(batch)

    char, urls['character'] = api(
        token, f'/profile/wow/character/{CHARACTER}/professions', 'profile')

    stamp = utc_stamp()
    digest = hashlib.sha256()
    for kind in ('houses', 'commodities'):
        digest.update(json.dumps(docs[kind], sort_keys=True).encode('utf-8', 'replace'))
    fingerprint = digest.hexdigest()[:16]

    meta = {
        'retrieved_at': stamp,
        'fingerprint': fingerprint,
        'houses_rows': sum(1 for r in rows if r[3] == 'h'),
        'commodities_rows': sum(1 for r in rows if r[3] == 'c'),
        'houses_url': urls['houses'].split('?')[0],
        'commodities_url': urls['commodities'].split('?')[0],
        'character_url': urls['character'].split('?')[0],
    }
    ah_store.replace(
        rows, meta,
        character={'payload': json.dumps(char), 'retrieved_at': stamp,
                   'url': urls['character']},
    )

    count, items = ah_store.status()
    STATE.mkdir(parents=True, exist_ok=True)
    with LOG.open('a', encoding='utf-8') as handle:
        handle.write(f'{stamp} fp={fingerprint} rows={count} items={items} '
                     f'houses={meta["houses_rows"]} commodities={meta["commodities_rows"]}\n')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - cron needs a non-zero exit
        print(f'AH sync failed: {type(exc).__name__}: {exc}', file=sys.stderr)
        sys.exit(1)