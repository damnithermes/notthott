#!/usr/bin/env python3
"""snapshot.py — one process, one parse, every section a HUD/planner turn needs.

A turn reads the dump several times (character, quests, dungeons, flightPaths,
xpGains, completedQuests), each as a fresh parse_dump.py subprocess — after the
parsed-JSON cache that is ~0.13s/slice but still a process spawn + tool round-trip
per slice. This collapses the read into ONE call: load the cached root once, then
emit the sections requested. Slices are byte-identical to parse_dump.py --slice
(they come from the same parser + cache), so downstream tools see no change.

Usage:
  snapshot.py [--dump PATH] [--character NAME] [--all] [--slices s1,s2] [--json]
    --dump      HermesAddon.lua path (default: scratch cache copy)
    --character character key or prefix (default: Douglas)
    --all       emit every captured section plus the completed-quests artifact
    --slices    comma list, e.g. "character,quests,dungeons,flightPaths,xpGains"
                (default: character,quests,dungeons,flightPaths,xpGains)
    --json      single JSON object {section: data, ..., 'completed': {...}}
    --no-cache  force a live Lua parse (bypass the parsed-JSON cache)
Emits section sizes to stdout in default mode; use --json for the full payload.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PARSER_DIR = os.path.expanduser('~/.hermes/skills/wow-forever/addon/scripts')
if PARSER_DIR not in sys.path:
    sys.path.insert(0, PARSER_DIR)
from parse_dump import load_root  # same parser + cache as parse_dump.py

DUMP_DEFAULT = os.path.expanduser('~/.hermes/cache/scratch/hermesaddon/HermesAddon.lua')
# Character state lives in wow-character/<slug>/ (STATE-CONTRACT.md), resolved
# from WOW_FOREVER_HOME or the tree (gps -> scripts -> router -> wow-sync -> repo).
REPO_ROOT = Path(os.environ.get('WOW_FOREVER_HOME') or Path(__file__).resolve().parents[4])
COMPLETED_DEFAULT = str(REPO_ROOT / 'wow-character/douglas-falcon/douglas-completed-quests.json')
DEFAULT_SLICES = ['character', 'quests', 'dungeons', 'flightPaths', 'xpGains']


def resolve_char(root, name):
    req = root.get('characters') if isinstance(root, dict) else None
    if not req:
        sys.exit('no characters in dump')
    if name in req:
        return name, req[name]
    hits = [k for k in req if name.lower() in k.lower()]
    if len(hits) == 1:
        return hits[0], req[hits[0]]
    if len(hits) > 1:
        sys.exit(f'character {name!r} ambiguous: {hits}')
    sys.exit(f'no character matching {name!r} (have: {list(req)})')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dump', default=DUMP_DEFAULT)
    ap.add_argument('--character', default='Douglas')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--slices', default=','.join(DEFAULT_SLICES))
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--no-cache', action='store_true')
    args = ap.parse_args()

    if not os.path.exists(args.dump):
        sys.exit(f'dump not found: {args.dump} (run ~/.hermes/scripts/fetch-hermesaddon.sh first)')
    t0 = time.time()
    root = load_root(Path(args.dump), cache=not args.no_cache)
    key, char = resolve_char(root, args.character)
    all_have = ['questDb', 'recipes', 'professions', 'cooldowns', 'auctions', 'bags',
                'bank', 'mail', 'equipment', 'reputation']
    slices = DEFAULT_SLICES + all_have if args.all else [s.strip() for s in args.slices.split(',') if s.strip()]
    out = {}
    for s in slices:
        v = char.get(s)
        if v is not None:
            out[s] = v
    # completed-quests artifact (separate file, built by refresh_completed_quests.py)
    if args.all:
        if os.path.exists(COMPLETED_DEFAULT):
            out['completed'] = json.load(open(COMPLETED_DEFAULT, encoding='utf-8'))
        else:
            # Name the tool, not a neighbour's path: a module reaches a neighbour
            # through its contract, never by embedding router/ paths.
            out['completed'] = {'note': f'missing {COMPLETED_DEFAULT}; run '
                                        f'refresh_completed_quests.py (leveling gps)'}
    out['_meta'] = {'character': key, 'capturedAt': char.get('dumpedAt'),
                    'load_ms': int((time.time() - t0) * 1000)}

    if args.json:
        print(json.dumps(out, default=str, ensure_ascii=False))
        return
    for s, v in out.items():
        if s == '_meta':
            continue
        if isinstance(v, dict):
            print(f"{s}: dict[{len(v)}] keys={sorted(v.keys())[:10]}")
        elif isinstance(v, list):
            print(f"{s}: list[{len(v)}]")
        else:
            print(f"{s}: {type(v).__name__}")
    print(f"_meta: {out['_meta']}")


if __name__ == '__main__':
    main()
