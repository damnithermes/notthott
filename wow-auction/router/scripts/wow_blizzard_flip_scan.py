#!/usr/bin/env python3
"""Pure-Blizzard AH min-vs-median scan (one reader, no TSM prices).

Reads the snapshot through `ah_contract.py`: the market scope, the freshness
bound and the depth come from the cache meta, and a missing, stale or foreign
snapshot refuses by name instead of being scanned anyway. Prints ranked
underpriced listings where the cheapest listing is <= ratio * median and the
resale net after the configured AH cut clears the minimum. Names come from the
KB, and are decoration: a missing KB never changes the match set.

Usage:
  python3 wow_blizzard_flip_scan.py
  python3 wow_blizzard_flip_scan.py --max-age-minutes 25
  python3 wow_blizzard_flip_scan.py --house 113 --cut 0.07
  python3 wow_blizzard_flip_scan.py --json      # the scan document on stdout
  python3 wow_blizzard_flip_scan.py --self-test

`--json` prints `wow-auction-flip-scan/1`: the ranked matches, the names it
resolved, the snapshot's freshness and the floor the filter applied. A refusal
is `{"ok": false, "refused": ...}` on stdout with exit 3. The site dispatches
this mode.

Exit codes: 0 ok, 2 usage, 3 refused (named code in JSON), 1 operational.
"""
import argparse
import json
import sqlite3
import sys

import ah_contract
import ah_settings

MIN_LISTINGS = 5
MAX_RATIO = 0.60  # cheapest listing at most 60% of the median
MIN_NET = 10000   # 1g after the AH cut
SCHEMA = "wow-auction-flip-scan/1"


def money(c):
    return f'{c // 10000}g {(c % 10000) // 100}s {c % 100}c'


def scan(cfg, db_path=None, now=None, max_age_minutes=None, with_names=True):
    """Return (rows, names, snapshot). Raises Refusal before scanning a bad cache."""
    snap = ah_contract.read(cfg, db_path=db_path, now=now, with_offers=True,
                            max_age_minutes=max_age_minutes)
    cut = cfg['market']['cut']
    out = []
    for item_id, offers in sorted(snap.offers.items()):
        if len(offers) < MIN_LISTINGS:
            continue
        units = [unit for unit, _qty, _source in offers]
        low = units[0]
        median = ah_contract.median_int(units)
        if median is None:
            continue
        if low < 100 or median < 100 or low > median:
            continue
        ratio = low / median
        if ratio > MAX_RATIO:
            continue
        net_after_cut = int(median * (1 - cut)) - low
        if net_after_cut < MIN_NET:
            continue
        out.append({
            'itemID': int(item_id),
            'source': '+'.join(sorted({source for _u, _q, source in offers})),
            'low': low, 'median': median, 'listings': len(units),
            'ratio': round(ratio, 3), 'net_after_cut': net_after_cut,
        })
    out.sort(key=lambda r: (-r['net_after_cut'], r['itemID']))

    names = {}
    if with_names:
        try:
            con = sqlite3.connect(f'file:{ah_settings.kb_db()}?mode=ro', uri=True)
            ids = [str(r['itemID']) for r in out[:25]]
            if ids:
                names = {str(i): n for i, n in con.execute(
                    f"SELECT id, name FROM items WHERE id IN ({','.join(ids)})") if n}
            con.close()
        except Exception:  # noqa: BLE001 - names are decoration, not the scan
            names = {}
    return out, names, snap


def document(rows, names, snap):
    """The scan's own document: the matches, the names, and the floor applied.

    The floor travels with the matches because a page that showed matches
    without it would invite a reader to think the list was exhaustive, and a
    filter whose own figures are not in the document is a filter nobody can
    check. `absent.check` reads this block: it is always present, and its three
    numbers are never defaulted.
    """
    return {
        'schema': SCHEMA, 'ok': True,
        'matches': rows, 'names': names,
        'freshness': snap['freshness'], 'market': snap['market'],
        'scope': snap['scope'], 'sources': snap['sources'],
        'floor': {'min_listings': MIN_LISTINGS, 'max_ratio': MAX_RATIO,
                  'min_net_copper': MIN_NET},
    }


def self_test():
    """Fixture-driven: the depth merge, the dislocation filter and the refusals."""
    import tempfile

    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    def refusal(code, fn):
        try:
            fn()
        except ah_settings.Refusal as exc:
            return exc.code == code
        except Exception:  # noqa: BLE001 - any other error is a failure
            return False
        return False

    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    moment = ah_contract.parse_now("2026-12-03T00:10:00Z")
    doc = ah_contract.load_fixture()
    with tempfile.TemporaryDirectory() as tmp:
        db = ah_contract.build_fixture(doc, f"{tmp}/canary.db")
        rows, _names, snap = scan(cfg, db_path=db, now=moment, with_names=False)
        check("the scan reads through the contract", snap["schema"] == ah_contract.SCHEMA)
        check("exactly the planted dislocation matches",
              [r["itemID"] for r in rows] == [1003], str(rows))
        check("depth below the listing floor is skipped",
              1000 not in {r["itemID"] for r in rows} and len(snap.offers[1000]) == 4)
        check("min, median and net come from the merged book",
              rows[0]["low"] == 5000 and rows[0]["median"] == 500000
              and rows[0]["net_after_cut"] == int(500000 * (1 - 0.07)) - 5000,
              str(rows[0]))
        check("source labels name both books when an item spans them",
              rows[0]["source"] == "h", rows[0]["source"])

        stale = json.loads(json.dumps(doc))
        for key in ("retrieved_at", "houses_retrieved_at", "commodities_retrieved_at",
                    "professions_retrieved_at"):
            stale["meta"][key] = "20200101T000000Z"
        stale_db = ah_contract.build_fixture(stale, f"{tmp}/stale.db")
        check("a stale snapshot refuses stale_snapshot",
              refusal("stale_snapshot",
                      lambda: scan(cfg, db_path=stale_db, now=moment, with_names=False)))
        other = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                                   cli={"market.house": 111}, env={})
        check("a foreign market refuses market_mismatch",
              refusal("market_mismatch",
                      lambda: scan(other, db_path=db, now=moment, with_names=False)))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(__doc__ or "wow_blizzard_flip_scan").splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ah_settings.add_arguments(parser)
    parser.add_argument('--max-age-minutes', type=float, metavar='MIN',
                        help='refuse a stale snapshot (default $WOW_AUCTION_MAX_AGE_MIN or 180)')
    parser.add_argument('--now', metavar='STAMP',
                        help='replay instant for the freshness bound (a gate pins it)')
    parser.add_argument('--json', action='store_true',
                        help='print the scan document (wow-auction-flip-scan/1) on '
                             'stdout; the site dispatches this mode')
    parser.add_argument('--self-test', action='store_true',
                        help='run the fixture-driven scan self-test and exit')
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        if args.json:
            print(json.dumps({'ok': False, 'refused': exc.code,
                              'detail': exc.detail}, indent=2))
        else:
            print(f'REFUSED {exc.code}: {exc.detail}')
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0
    try:
        out, names, snap = scan(cfg, now=args.now, max_age_minutes=args.max_age_minutes)
    except ah_settings.Refusal as exc:
        if args.json:
            print(json.dumps({'ok': False, 'refused': exc.code,
                              'detail': exc.detail}, indent=2))
        else:
            print(f'REFUSED {exc.code}: {exc.detail}')
        return 3

    if args.json:
        # The document carries every match, not the text run's top 25, and the
        # floor the filter applied: a page that showed matches without the floor
        # would invite a reader to think the list was exhaustive.
        print(json.dumps(document(out, names, snap), indent=2, sort_keys=True,
                         default=str))
        return 0

    for r in out[:25]:
        print(f"{r['itemID']:7d} {str(names.get(str(r['itemID']), r['itemID']))[:38]:38s} "
              f"low={money(r['low']):>12s} median={money(r['median']):>12s} "
              f"ratio={r['ratio']:.2f} n={r['listings']:4d} "
              f"net={money(r['net_after_cut']):>12s} src={r['source']}")
    freshness = snap['freshness']
    print('MATCHES', len(out), ah_settings.label(cfg), 'AH', freshness['retrieved_at'],
          f"({freshness['age_seconds'] // 60}m old)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
