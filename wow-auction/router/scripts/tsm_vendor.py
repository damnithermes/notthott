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
  python3 tsm_vendor.py --replay testing/fixtures/tsm-vendor/expected.json
  python3 tsm_vendor.py --check-bindings
  python3 tsm_vendor.py --header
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

# The reads and writes of the answer. `lua_file` contents are the price
# source: a different vendorItems table prices differently. `path_arg` is
# the request read that selects which file is read; resolution through it
# must move the answer or every caller sees one file's prices.
BINDINGS = {
    'reads': {
        'lua_file': {'kind': 'source', 'varies': True,
                     'why': 'the TradeSkillMaster.lua vendorItems table is '
                            'the price source; different contents price '
                            'differently'},
        'path_arg': {'kind': 'request', 'varies': True,
                     'why': 'positional PATH (or $TSM_LUA/$TSM_SV_DIR '
                            'resolution) selects which SavedVariables file '
                            'is read'},
    },
    'writes': {
        'document': ['ok', 'source', 'path', 'observed_at', 'items'],
    },
}

DOCUMENT_FIELDS = tuple(BINDINGS['writes']['document'])


def check_writes(document):
    """Fail when the printed document drifts from BINDINGS."""
    if tuple(document.keys()) != DOCUMENT_FIELDS:
        raise ValueError(
            f'tsm_vendor document fields drifted from BINDINGS: {sorted(document)}')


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
    """{item id: copper} from a SavedVariables text; non-positive prices dropped.

    Only rows at the vendorItems table's own depth count: a row inside any
    nested table, at any depth, is skipped (a nested ``["i:1"] = 7`` is not
    a vendor price, however plausible its shape). Scanning resumes at the
    top level once the nested table closes, so later top-level rows count.
    """
    body = block(text, VENDOR_KEY)
    out = {}
    depth = 0
    index = 0
    while index < len(body):
        char = body[index]
        if char == '{':
            depth += 1
            index += 1
            continue
        if char == '}':
            depth = max(0, depth - 1)
            index += 1
            continue
        if depth == 0:
            match = _ITEM.match(body, index)
            if match:
                price = int(float(match.group(2)))
                if price > 0:
                    out[int(match.group(1))] = price
                index = match.end()
                continue
        index += 1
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
    counts = {'checks': 0}

    def check(label, condition, detail=''):
        counts['checks'] += 1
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
           '["nested"] = {["i:1"] = 7, ["deeper"] = {["i:9999"] = 424242}},\n'
           '["i:4601"] = 10000,\n'
           '},\n'
           '["other"] = {["i:851"] = 1},\n}\n')
    prices = parse_vendor_items(lua)
    check('vendorItems parse to copper keyed by item id',
          prices.get(851) == 2023 and prices.get(2678) == 2, str(prices))
    check('nested i:1 row is absent (not a top-level vendorItems row)',
          1 not in prices, str(prices))
    check('deeper nested i:9999 row is absent (nested at any depth)',
          9999 not in prices, str(prices))
    check('top-level row after a nested table is still parsed (i:4601)',
          prices.get(4601) == 10000, str(prices))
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
    print(f"\nself-test: {counts['checks']} checks passed; 1 canary "
          '(db_paths without TSM_SV_DIR) refused missing_dependency by name')
    print('self-test ok')
    return 0


def _lua_text(prices):
    """A minimal SavedVariables text holding `prices` as vendorItems rows."""
    rows = ''.join(f'["i:{item}"] = {copper},\n'
                   for item, copper in sorted(prices.items()))
    return (f'TradeSkillMasterDB = {{\n["{VENDOR_KEY}"] = {{\n{rows}}},\n}}\n')


def replay(expectation_path):
    """Parse the fixture .lua named by the expectation and compare by hand."""
    path = Path(expectation_path)
    if not path.is_file():
        print(f'replay: cannot open expectation {path}', file=sys.stderr)
        return 2
    exp = json.loads(path.read_text(encoding='utf-8'))
    if not str(exp.get('source') or '').strip():
        print('replay: expectation carries no source', file=sys.stderr)
        return 2
    lua = Path(exp['lua'])
    if not lua.is_absolute():
        lua = path.parent / lua
    if not lua.is_file():
        print(f'replay: cannot open fixture lua {lua}', file=sys.stderr)
        return 2
    got = parse_vendor_items(lua.read_text(encoding='utf-8', errors='replace'))
    want = {int(k): int(v) for k, v in exp['expected_items'].items()}
    if got != want:
        print(f'replay: items differ:\n got {got}\nwant {want}', file=sys.stderr)
        return 1
    absent = [int(item) for item in exp.get('expected_absent_items') or []]
    leaked = [item for item in absent if item in got]
    if leaked:
        print(f'replay: expected-absent item(s) leaked: {leaked}', file=sys.stderr)
        return 1
    counts = exp.get('expected_counts') or {}
    if counts.get('positive_prices') != len(got):
        print(f"replay: counts differ: {len(got)} != "
              f"{counts.get('positive_prices')}", file=sys.stderr)
        return 1
    n = len(want) + 1 + len(absent)
    print(f'replay: PASS {n} hand-checked case(s) over {len(got)} price(s)')
    return 0


def check_bindings():
    """Prove each `varies: True` read actually moves the parsed prices."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        first = root / 'TradeSkillMaster.lua'
        second = root / 'other' / 'TradeSkillMaster.lua'
        second.parent.mkdir(parents=True)
        first.write_text(_lua_text({851: 2023}), encoding='utf-8')
        second.write_text(_lua_text({851: 999999}), encoding='utf-8')
        base, _stamp = read_vendor_prices(first)
        # Source read: same path, different vendorItems contents.
        first.write_text(_lua_text({851: 7}), encoding='utf-8')
        changed, _stamp = read_vendor_prices(first)
        assert changed != base, 'lua_file (source) is bound to a constant'
        # Request read: a different path selects a different file's prices.
        other, _stamp = read_vendor_prices(second)
        assert other != changed and other != base, \
            'path_arg (request) is bound to a constant'
    print('check-bindings: PASS 2 varying read(s) reach the answer')
    return 0


def header_document():
    """Provenance header: script mtime is the content stamp, never a clock."""
    try:
        stamp = datetime.fromtimestamp(
            Path(__file__).stat().st_mtime, timezone.utc).isoformat(timespec='seconds')
    except OSError:
        stamp = 'unrecorded'
    return {'header': {
        'source': 'wow-auction/router/scripts/tsm_vendor.py',
        'build': 'tsm-vendor/1',
        'generated_at': stamp,
        'content_checked_at': stamp,
        'age_basis': 'observed_at is the TradeSkillMaster.lua file mtime '
                     '(UTC); prices are never aged by a page clock',
        'bindings': BINDINGS,
    }}


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or 'tsm_vendor').splitlines()[0])
    parser.add_argument('path', nargs='?', help='TradeSkillMaster.lua (default: resolved)')
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--replay', metavar='PATH',
                        help='compare against a hand-checked expectation JSON')
    parser.add_argument('--check-bindings', action='store_true')
    parser.add_argument('--header', action='store_true',
                        help='print the provenance header as JSON')
    args = parser.parse_args(argv)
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
        prices, stamp = read_vendor_prices(args.path)
    except ah_settings.Refusal as exc:
        print(json.dumps({'ok': False, 'refused': exc.code, 'detail': exc.detail}, indent=2))
        return 3
    document = {
        'ok': True, 'source': 'TSM SavedVariables',
        'path': str(Path(args.path) if args.path else saved_variables_path()),
        'observed_at': stamp.isoformat(timespec='seconds'),
        'items': {str(item): prices[item] for item in sorted(prices)},
    }
    check_writes(document)
    print(json.dumps(document, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
