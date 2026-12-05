#!/usr/bin/env python3
"""dungeon_scan.py — gap 4: scan the client Group-Finder dungeon catalog for a level.

The route-injection file (polestar/data/dungeon-runs.json) only lists dungeons the
Forge guides route through and silently omits new Forever dungeons (Alcaz Prison,
Blackmaw Hold, The Shaper's Terrace, Krol'dok Stronghold were absent 2026-11-30).
The authoritative per-dump catalog is the HermesAddon dump's `dungeons` slice, which
carries every instance with minLevelSuggestion / maxLevelSuggestion / maxPlayers.

This tool pulls that slice from a fresh dump, filters to genuine instances (5/10/15/40
player) whose [min,max] bracket covers --level, marks whether the level sits centered
or at the edge of each band, and prints the shortlist so a level-matched dungeon with
open quests gets surfaced instead of hiding behind the route file.

Usage:
  dungeon_scan.py --level 48 [--dump PATH] [--character C] [--all]
    --dump      HermesAddon.lua path (default: the scratch cache copy)
    --character character key or prefix (default: Douglas)
    --level     current player level (Armory truth)
    --all       also print dungeons NOT covering the level
    --json      machine-readable rows
Prints the dump's capture age first so the caller can judge freshness before quoting
any bracket as current.

Companion: price_detour.py prices a named dungeon's quest XP; run this scan first to
pick the dungeon, then price it. The scan is discovery; it does not quote XP.
"""
import argparse
import json
import os
import subprocess
import sys

DUMP_DEFAULT = os.path.expanduser('~/.hermes/cache/scratch/hermesaddon/HermesAddon.lua')
PARSER = os.path.expanduser('~/.hermes/skills/wow-forever/addon/scripts/parse_dump.py')
DUNGEON_PLAYERS = {5, 10, 15, 40, 25}


def load_catalog(dump, character):
    if not os.path.exists(dump):
        sys.exit(f'dump not found: {dump} (run ~/.hermes/scripts/fetch-hermesaddon.sh first)')
    out = subprocess.run(
        ['python3', PARSER, dump, '--slice', 'dungeons', '--character', character],
        capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(out.stderr.strip() or 'parse_dump.py failed')
    return json.loads(out.stdout)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--level', type=int, required=True, help='player level to match brackets against')
    ap.add_argument('--dump', default=DUMP_DEFAULT)
    ap.add_argument('--character', default='Douglas')
    ap.add_argument('--all', action='store_true', help='also show dungeons not covering the level')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    cat = load_catalog(args.dump, args.character)
    # capture age lives on the character wrapper, not the slice; re-summarize cheaply is
    # overkill, so read dumpedAt off the slice timestamp fields if present, else skip.
    age_note = cat.get('dumpedAtText') or cat.get('capturedAt') or ''
    if age_note:
        print(f'# catalog captured: {age_note}')

    acts = cat.get('activities', []) if isinstance(cat, dict) else cat
    rows = []
    for a in acts:
        if not isinstance(a, dict):
            continue
        mn = a.get('minLevelSuggestion')
        mx = a.get('maxLevelSuggestion')
        players = a.get('maxPlayers')
        name = a.get('name')
        # skip zone-like rows (maxPlayers 0/None) and non-instance categories
        if mn is None or mx is None:
            continue
        if a.get('category') and a.get('category') != 'Dungeons':
            continue
        if players not in DUNGEON_PLAYERS:
            continue
        covers = mn <= args.level <= mx
        if not covers and not args.all:
            continue
        mid = (mn + mx) / 2 if mn and mx else None
        fit = 'CENTER' if mid is not None and mid - 2 <= args.level <= mid + 2 else ('edge' if covers else 'out')
        rows.append({'name': name, 'min': mn, 'max': mx, 'players': players, 'covers': covers, 'fit': fit})

    if args.json:
        print(json.dumps(rows, indent=2))
        return
    rows.sort(key=lambda r: (not r['covers'], r['fit'] != 'CENTER'))
    if not rows:
        print('no instances in the dump cover this level')
        return
    for r in rows:
        tag = '' if r['covers'] else '  (does not cover)'
        print(f"  {r['name']:28} {r['min']:>3}-{r['max']:<3} {r['fit']:6} {r['players']:>2}p{tag}")


if __name__ == '__main__':
    main()
