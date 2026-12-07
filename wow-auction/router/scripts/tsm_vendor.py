#!/usr/bin/env python3
"""tsm_vendor.py — minimal in-repo reader for TSM SavedVariables vendor prices.

Reads the `g@ @internalData@vendorItems` table out of TradeSkillMaster.lua and
returns whole-copper vendor prices keyed by item id, plus the file's mtime as
the observed stamp. That is the whole job: `wow_vendor_watch.py` used to import
`tsm_query` from the operator's HUD skill scripts for exactly this parse, and
when those scripts moved the site's vendor watch refused `missing_dependency`
on every live request (docs/qa/v1_0_baseline.md section 3). The reader now
lives here so a clean clone needs no HUD scripts on its path.

Provenance: the block-extraction and price-parse behaviour is the operator's
own HUD skill script `tsm_query.py` (copies survive under
~/.hermes/cache/skillopt/wow-forever-hud/ in the baseline, snapshot and
candidate epochs; the functions used here are identical in every copy
checked). Only the vendorItems slice is vendored — the HUD reader's AH-cache,
ledger, inventory and craft paths stay with the HUD — and its private
`money()` formatter is deliberately not copied: prices here are copper, and
display formatting is `ah_money.format_copper`'s one job.

Path resolution, first hit wins:
  $TSM_LUA            explicit SavedVariables file
  $TSM_SV_DIR         directory holding TradeSkillMaster.lua
  db_paths.TSM_SV_DIR the wow-forever-db namespace (ah_settings.load_db_paths)
  a default under ~/.hermes/cache/scratch/tsm/ (the operator stub layout)

A missing file refuses `missing_dependency` naming the path; a file with no
vendorItems prices refuses `tsm_empty`. Never a stale or guessed price.

Usage:
  python3 tsm_vendor.py [--self-test] [PATH]
Prints {"ok": true, "source": ..., "path": ..., "observed_at": ..., "items":
{"<item id>": <copper>}}; refusals are {"ok": false, "refused": ...} exit 3.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import ah_settings

VENDOR_KEY = 'g@ @internalData@vendorItems'
_ITEM = re.compile(r'\["i:(\d+)"\] = (-?[0-9.]+)')
_DEFAULT_SV = (Path.home() / '.hermes/cache/scratch/tsm/wow-stub'
               / 'World of Warcraft/_forever_/WTF/Account/HermesStub'
               / 'SavedVariables/TradeSkillMaster.lua')


def saved_variables_path():
    """Where TradeSkillMaster.lua is expected; env and db_paths win over default."""
    if os.environ.get('TSM_LUA'):
        return Path(os.environ['TSM_LUA'])
    if os.environ.get('TSM_SV_DIR'):
        return Path(os.environ['TSM_SV_DIR']) / 'TradeSkillMaster.lua'
    try:
        sv_dir = getattr(ah_settings.db_paths_module(), 'TSM_SV_DIR', None)
    except (ah_settings.Refusal, AttributeError):
        return _DEFAULT_SV
    if sv_dir:
        return Path(sv_dir) / 'TradeSkillMaster.lua'
    # A db_paths module without TSM_SV_DIR (e.g. one defining only KB_DB/AH_DB)
    # falls through to the default stub path, which read_vendor_prices then
    # refuses as missing_dependency — never an AttributeError traceback.
    return _DEFAULT_SV


def block(text, key):
    """Return the Lua table body for a top-level string key (brace-depth scan)."""
    start = text.find(f'["{key}"]')
    if start < 0:
        return ''
    brace = text.find('{', start)
    if brace < 0:
        return ''
    depth = 0
    for i in range(brace, len(text)):
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return text[brace + 1:i]
    return ''


def parse_vendor_items(text):
    """{item id: copper} from a SavedVariables text; non-positive prices dropped."""
    out = {}
    for match in _ITEM.finditer(block(text, VENDOR_KEY)):
        price = int(float(match.group(2)))
        if price > 0:
            out[int(match.group(1))] = price
    return out


def read_vendor_prices(path=None):
    """(prices, observed stamp) from TradeSkillMaster.lua, or a named refusal."""
    file = Path(path) if path else saved_variables_path()
    if not file.is_file():
        raise ah_settings.Refusal(
            'missing_dependency',
            f'TSM SavedVariables not found at {file}; set TSM_LUA or TSM_SV_DIR, '
            'or pass a dated vendor price file (--vendor-json)')
    try:
        text = file.read_text(encoding='utf-8', errors='replace')
    except OSError as exc:
        raise ah_settings.Refusal(
            'missing_dependency', f'cannot read TSM SavedVariables {file}: {exc}')
    prices = parse_vendor_items(text)
    if not prices:
        raise ah_settings.Refusal(
            'tsm_empty', f'no TSM vendorItems prices in SavedVariables at {file}')
    stamp = datetime.fromtimestamp(file.stat().st_mtime, timezone.utc)
    return prices, stamp


def self_test():
    import tempfile

    failures = []

    def check(label, condition, detail=''):
        if condition:
            print(f'  ok   {label}')
        else:
            failures.append(f'{label}: {detail}')

    def refusal(code, fn):
        try:
            fn()
        except ah_settings.Refusal as exc:
            return exc.code == code, exc.detail
        except Exception as exc:  # noqa: BLE001 - any other error is a failure
            return False, f'{type(exc).__name__}: {exc}'
        return False, 'no refusal'

    lua = ('TradeSkillMasterDB = {\n'
           f'["{VENDOR_KEY}"] = {{\n'
           '["i:851"] = 2023,\n["i:2678"] = 2,\n["i:999"] = 0,\n["i:998"] = -5,\n'
           '["nested"] = {["i:1"] = 7},\n},\n'
           '["other"] = {["i:851"] = 1},\n}\n')
    prices = parse_vendor_items(lua)
    check('vendorItems parse to copper keyed by item id',
          prices.get(851) == 2023 and prices.get(2678) == 2, str(prices))
    check('non-positive prices are dropped', 999 not in prices and 998 not in prices,
          str(prices))
    check('absent vendorItems parses empty', parse_vendor_items('x = {}') == {})

    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / 'TradeSkillMaster.lua'
        ok, detail = refusal('missing_dependency', lambda: read_vendor_prices(file))
        check('missing SavedVariables refuses missing_dependency naming the path',
              ok and 'TradeSkillMaster.lua' in detail, detail)
        file.write_text(lua, encoding='utf-8')
        got, stamp = read_vendor_prices(file)
        check('read back round-trips', got.get(851) == 2023 and stamp.tzinfo is not None,
              str(got))
        file.write_text('TradeSkillMasterDB = {}\n', encoding='utf-8')
        ok, _detail = refusal('tsm_empty', lambda: read_vendor_prices(file))
        check('a file with no vendorItems refuses tsm_empty', ok)

        # Canary: a planted db_paths module without TSM_SV_DIR (the
        # auction_plan_fixture shape: only KB_DB/AH_DB) must fall through to
        # the default stub path and refuse missing_dependency by name —
        # never an AttributeError traceback.
        planted = Path(tmp) / 'dbns'
        planted.mkdir()
        (planted / 'db_paths.py').write_text(
            "from pathlib import Path\n"
            "KB_DB = Path('/tmp/kb.db')\nAH_DB = Path('/tmp/ah.db')\n",
            encoding='utf-8', newline='')
        saved_ns = ah_settings.DB_NS
        saved_default = _DEFAULT_SV
        saved_env = {k: os.environ.get(k) for k in ('TSM_LUA', 'TSM_SV_DIR')}
        try:
            ah_settings.DB_NS = planted
            globals()['_DEFAULT_SV'] = Path(tmp) / 'no-stub' / 'TradeSkillMaster.lua'
            for key in saved_env:
                os.environ.pop(key, None)
            check('db_paths without TSM_SV_DIR falls through to the default stub path',
                  saved_variables_path() == _DEFAULT_SV,
                  str(saved_variables_path()))
            ok, detail = refusal('missing_dependency', lambda: read_vendor_prices())
            check('db_paths without TSM_SV_DIR refuses missing_dependency by name',
                  ok, detail)
        finally:
            ah_settings.DB_NS = saved_ns
            globals()['_DEFAULT_SV'] = saved_default
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    if failures:
        print(f'\nself-test FAILED: {len(failures)} failure(s)')
        for line in failures:
            print(f'  - {line}')
        return 1
    print('\nself-test ok')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or 'tsm_vendor').splitlines()[0])
    parser.add_argument('path', nargs='?', help='TradeSkillMaster.lua (default: resolved)')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        prices, stamp = read_vendor_prices(args.path)
    except ah_settings.Refusal as exc:
        print(json.dumps({'ok': False, 'refused': exc.code, 'detail': exc.detail}, indent=2))
        return 3
    print(json.dumps({
        'ok': True, 'source': 'TSM SavedVariables',
        'path': str(Path(args.path) if args.path else saved_variables_path()),
        'observed_at': stamp.isoformat(timespec='seconds'),
        'items': {str(item): prices[item] for item in sorted(prices)},
    }, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
