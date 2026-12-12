#!/usr/bin/env python3
"""Refresh the current-state AH SQLite cache from Blizzard.

This is the operator command `docs/data.md` names. The hourly no-agent job
(`0 * * * *`, script `wow_ah_sync.py`) calls the compatibility dispatcher at
`~/.hermes/scripts/wow_ah_sync.py`, which execs this file, so a manual run and
the schedule are the same implementation. Run it, then read
`testing/data_census.py` to see the age.

Market scope (region/faction/ruleset/house/cut) and player scope (character
slug, professions) come from ah_settings.py: CLI > WOW_AUCTION_* env > the
committed defaults at wow-auction/router/settings/defaults.json. Nothing in
this file names a character, house or ruleset.

Fetches the scoped house auctions and commodities plus the player's profession
state, then swaps all of it into one transaction. Prints nothing on success; a
refusal exits 3 with a named code in JSON, an operational failure exits 1.

State: ~/.hermes/scripts/state/wow-ah-sync.log (or --log / $WOW_AUCTION_STATE)
Cache: wow-sync/databases/recipes/wow-forever-db/ah_cache.db (via ah_store)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import ah_players
import ah_settings

STATE = Path(os.environ.get("WOW_AUCTION_STATE") or Path.home() / ".hermes/scripts/state")
LOG = STATE / "wow-ah-sync.log"

ah_store = None
bf = None


def load_deps():
    """Import the shared DB client only when a live run needs it."""
    global ah_store, bf
    ah_settings.db_paths_module()
    tools = str(ah_settings.tools_dir())
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import ah_store as _ah_store  # noqa: E402
    import blizzard_forever as _bf  # noqa: E402
    ah_store, bf = _ah_store, _bf


def utc_stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def api(token, path, namespace):
    try:
        return bf.call(token, path, namespace)
    except SystemExit as exc:
        raise ah_settings.Refusal(
            'api_failed', f'Blizzard API call {path} failed: {exc}') from exc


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


def build_meta(cfg, urls, rows, stamp, fingerprint):
    """Cache meta: scope, per-source provenance, depth counts, settings digest.

    Freshness and depth travel with the data, so a reader can refuse an old or
    thin snapshot instead of pricing from it. `ah_contract.py` is the only
    consumer; the per-source stamps are what it reports.
    """
    market = cfg['market']
    houses = [row for row in rows if row[3] == 'h']
    commodities = [row for row in rows if row[3] == 'c']
    return {
        'retrieved_at': stamp,
        'houses_retrieved_at': stamp,
        'commodities_retrieved_at': stamp,
        'professions_retrieved_at': stamp,
        'fingerprint': fingerprint,
        'houses_rows': len(houses),
        'commodities_rows': len(commodities),
        'houses_units': sum(row[2] for row in houses),
        'commodities_units': sum(row[2] for row in commodities),
        'items_total': len({row[0] for row in rows}),
        'houses_url': urls['houses'].split('?')[0],
        'commodities_url': urls['commodities'].split('?')[0],
        'character_url': urls['character'].split('?')[0],
        'character': cfg['player']['character'],
        'market_key': ah_settings.market_key(cfg),
        'region': market['region'],
        'faction': market['faction'],
        'ruleset': market['ruleset'],
        'house': market['house'],
        'realm': market['realm'] or '',
        'cut': market['cut'],
        'settings_source': cfg['settings_file']['path'],
        'settings_sha256': cfg['settings_file']['sha256'],
    }


def run(cfg, log_path=LOG):
    load_deps()
    cid, secret = bf.credentials()
    if not (cid and secret):
        raise ah_settings.Refusal(
            'missing_credentials',
            'no Blizzard credentials in the environment (values are never printed)')
    try:
        token = bf.token(cid, secret)
    except Exception as exc:  # noqa: BLE001 - network/auth failure, never the secret
        raise ah_settings.Refusal(
            'auth_failed', f'token request failed: {type(exc).__name__}') from exc
    scope = ah_settings.endpoints(cfg)

    docs, urls, rows = {}, {}, []
    for kind, path in scope['auctions'].items():
        docs[kind], urls[kind] = api(token, path, 'dynamic')
        rows.extend(rows_for(kind, docs[kind]))

    char, urls['character'] = api(token, scope['professions'], 'profile')

    stamp = utc_stamp()
    digest = hashlib.sha256()
    for kind in ('houses', 'commodities'):
        digest.update(json.dumps(docs[kind], sort_keys=True).encode('utf-8', 'replace'))
    fingerprint = digest.hexdigest()[:16]

    meta = build_meta(cfg, urls, rows, stamp, fingerprint)
    ah_store.replace(
        rows, meta,
        character={'payload': json.dumps(char), 'retrieved_at': stamp,
                   'url': urls['character']},
    )
    ah_players.put(cfg['player']['character'], json.dumps(char), stamp,
                   urls['character'])

    count, items = ah_store.status()
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('a', encoding='utf-8') as handle:
        handle.write(f'{stamp} market={ah_settings.market_key(cfg)} fp={fingerprint} '
                     f'rows={count} items={items} houses={meta["houses_rows"]} '
                     f'commodities={meta["commodities_rows"]}\n')


def self_test():
    """No network. Proves this job's scope comes from the resolver and that the
    payload parsing still handles both auction shapes."""
    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    scope = ah_settings.endpoints(cfg)
    check("houses endpoint follows the canary scope",
          scope['auctions']['houses'] == '/data/wow/ruleset/2/auctions/113',
          scope['auctions']['houses'])
    check("commodities endpoint appends the suffix",
          scope['auctions']['commodities'].endswith('/113/commodities'))
    check("professions endpoint follows the canary player",
          scope['professions'] == '/profile/wow/character/canary-player/professions')
    check("market key is stable", ah_settings.market_key(cfg) == 'us:horde:2:113')

    # negative control: the removed constant cannot come back through the env.
    cfg_env = ah_settings.resolve(
        env={'WOW_AUCTION_SETTINGS': str(ah_settings.CANARY_SETTINGS),
             'WOW_AUCTION_HOUSE': '777'})
    check("env override reaches the endpoint",
          ah_settings.endpoints(cfg_env)['auctions']['houses'].endswith('/777'))

    houses = {'data': {'auctions': [
        {'item': {'id': 100}, 'buyout': 1000, 'quantity': 4},
        {'item': {'id': 101}, 'buyout': 0, 'quantity': 1},
        {'item': {'id': 102}, 'unit_price': 7, 'quantity': 5},
        {'nope': True},
    ]}}
    house_rows = rows_for('houses', houses)
    check("house buyout divides by quantity",
          house_rows == [(100, 250, 4, 'h')], str(house_rows))
    commodities = {'data': {'auctions': [{'item': {'id': 102}, 'unit_price': 7,
                                          'quantity': 5}]}}
    check("commodity unit_price is used as-is",
          rows_for('commodities', commodities) == [(102, 7, 5, 'c')])

    check("missing settings refuses",
          self_refusal('missing_settings',
                       lambda: ah_settings.resolve(settings_path='/nonexistent/settings.json',
                                                   env={})))

    # meta is what the reader trusts for freshness, depth and provenance.
    urls = {'houses': 'https://us.api.blizzard.com/data/wow/ruleset/2/auctions/113?namespace=x',
            'commodities': 'https://us.api.blizzard.com/data/wow/ruleset/2/auctions/113/commodities?x=1',
            'character': 'https://us.api.blizzard.com/profile/wow/character/canary-player/professions?x=1'}
    meta = build_meta(cfg, urls, [(100, 250, 4, 'h'), (102, 7, 5, 'c'),
                                  (100, 300, 2, 'h')], '20261203T000000Z', 'fp')
    check("meta stamps every source",
          meta['houses_retrieved_at'] == meta['commodities_retrieved_at']
          == meta['professions_retrieved_at'] == meta['retrieved_at'] == '20261203T000000Z')
    check("meta carries depth counts",
          (meta['houses_rows'], meta['commodities_rows'], meta['houses_units'],
           meta['commodities_units'], meta['items_total']) == (2, 1, 6, 5, 2), str(meta))
    check("meta urls drop the query string",
          meta['houses_url'].endswith('/ruleset/2/auctions/113')
          and '?' not in meta['commodities_url'], str(meta['commodities_url']))
    check("meta names the market and the player",
          meta['market_key'] == 'us:horde:2:113' and meta['character'] == 'canary-player')

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def self_refusal(code, fn):
    try:
        fn()
    except ah_settings.Refusal as exc:
        return exc.code == code
    except Exception:  # noqa: BLE001 - any other error is a failure
        return False
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "wow_ah_sync").splitlines()[0])
    ah_settings.add_arguments(parser)
    parser.add_argument("--log", help=f"log file (default {LOG})")
    parser.add_argument("--dry-run", action="store_true",
                        help="resolve the scope and print the endpoints; no network, no writes")
    parser.add_argument("--self-test", action="store_true",
                        help="run the scope/parsing self-test and exit")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(json.dumps({'ok': False, 'refused': exc.code, 'detail': exc.detail}, indent=2))
        return 3
    if args.scope or args.dry_run:
        sys.stdout.write(ah_settings.scope_json(cfg))
        print("endpoints " + json.dumps(ah_settings.endpoints(cfg), sort_keys=True))
        print("no network calls" if args.dry_run else "scope only")
        return 0
    try:
        run(cfg, args.log or LOG)
    except ah_settings.Refusal as exc:
        print(json.dumps({'ok': False, 'refused': exc.code, 'detail': exc.detail}, indent=2))
        return 3
    except Exception as exc:  # noqa: BLE001 - cron needs a non-zero exit
        print(f'AH sync failed: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
