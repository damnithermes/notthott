#!/usr/bin/env python3
"""Regenerate douglas-completed-quests.json from a fresh Notthott dump.

Schema matches the existing artifact:
  character, captured_from, completed_count, resolved, unresolved_ids, quests[]
  quests[]: {id, name, level, zone, route_note}
Resolution: id->title/level/zone_area from forever-db quest.jsonl; ids that
don't resolve (7xxxx-99xxxx Forever range) are listed in unresolved_ids.

Lives in wow-leveling because it builds the drafter's completed-quests input;
the quest pack it reads is this module's own polestar checkout.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

# Repo root: NOTTHOTT_HOME wins, else this file's tree
# (gps -> scripts -> router -> wow-leveling -> repo).
REPO_ROOT = Path(os.environ.get('NOTTHOTT_HOME') or Path(__file__).resolve().parents[4])
QUEST_JSONL = REPO_ROOT / 'wow-leveling/router/polestar/polestar/forever-db/data/quest.jsonl'

# parse_dump.py ships with the Hermes wow-forever skill, outside this repo.
PARSE_DUMP = Path(os.environ.get(
    'WOW_PARSE_DUMP',
    str(Path.home() / '.hermes/skills/wow-forever/addon/scripts/parse_dump.py')))


def main():
    if len(sys.argv) < 3:
        print(__doc__); sys.exit(1)
    dump_file, out_file = sys.argv[1], sys.argv[2]

    if not QUEST_JSONL.is_file():
        print(f"missing quest pack: {QUEST_JSONL} (set NOTTHOTT_HOME)", file=sys.stderr)
        sys.exit(3)

    db = {}
    with open(QUEST_JSONL, encoding='utf-8') as handle:
        for line in handle:
            o = json.loads(line)
            db[o['id']] = o

    # dump_file may be raw Lua (SavedVariables) OR the parsed completedQuests
    # JSON slice. Distinguish: a Lua dump starts with a table assignment; a JSON
    # slice is a bare array of ints.
    with open(dump_file, encoding='utf-8') as handle:
        raw = handle.read().strip()
    if raw.startswith('['):
        ids = sorted(json.loads(raw))
    else:
        # raw Lua: parse_dump.py already knows how to slice it
        if not PARSE_DUMP.is_file():
            print(f"missing parser: {PARSE_DUMP} (set WOW_PARSE_DUMP)", file=sys.stderr)
            sys.exit(3)
        out = subprocess.run(
            [sys.executable, str(PARSE_DUMP),
             dump_file, '--slice', 'completedQuests', '--character', 'Douglas-6796'],
            capture_output=True, text=True)
        if out.returncode != 0:
            print(out.stderr); sys.exit(1)
        ids = sorted(json.loads(out.stdout))
    char = 'Douglas-6796'

    quests, unresolved = [], []
    for qid in ids:
        if qid in db:
            entry = db[qid]
            quests.append({
                'id': qid,
                'name': entry.get('title', f"Quest {qid}"),
                'level': entry.get('level', 0),
                'zone': entry.get('zone_area', 0),
                'route_note': ''
            })
        else:
            unresolved.append(qid)

    out = {
        'character': char,
        # Name the input actually read. A capture taken before 0.26 is still
        # called HermesAddon.lua, and the artifact must not claim otherwise.
        'captured_from': (f'{Path(dump_file).name} dump'
                          if not raw.startswith('[') else 'completedQuests JSON slice'),
        'completed_count': len(ids),
        'resolved': len(quests),
        'unresolved_ids': unresolved,
        'quests': quests,
    }
    # newline='' so Windows does not translate \n to \r\n: the artifact is diffed
    # and hashed like every other committed JSON.
    with open(out_file, 'w', encoding='utf-8', newline='') as f:
        json.dump(out, f, indent=1)
        f.write('\n')
    print(f"wrote {out_file}: {len(quests)} resolved, {len(unresolved)} unresolved, {len(ids)} total")

if __name__ == '__main__':
    main()
