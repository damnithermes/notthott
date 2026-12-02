#!/usr/bin/env python3
"""Regenerate douglas-completed-quests.json from a fresh HermesAddon dump.

Schema matches the existing artifact:
  character, captured_from, completed_count, resolved, unresolved_ids, quests[]
  quests[]: {id, name, level, zone, route_note}
Resolution: id->title/level/zone_area from forever-db quest.jsonl; ids that
don't resolve (7xxxx-99xxxx Forever range) are listed in unresolved_ids.
"""
import json, sys

def main():
    if len(sys.argv) < 3:
        print(__doc__); sys.exit(1)
    dump_file, out_file = sys.argv[1], sys.argv[2]

    db = {}
    for line in open('/home/ian/wow-forever/wow-leveling/router/polestar/polestar/forever-db/data/quest.jsonl'):
        o = json.loads(line)
        db[o['id']] = o

    # dump_file may be raw Lua (SavedVariables) OR the parsed completedQuests
    # JSON slice. Distinguish: a Lua dump starts with a table assignment; a JSON
    # slice is a bare array of ints.
    raw = open(dump_file).read().strip()
    if raw.startswith('['):
        ids = sorted(json.loads(raw))
    else:
        # raw Lua: parse_dump.py already knows how to slice it
        import subprocess
        out = subprocess.run(
            ['python3', '/home/ian/.hermes/skills/wow-forever/addon/scripts/parse_dump.py',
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
        'captured_from': 'HermesAddon.lua dump',
        'completed_count': len(ids),
        'resolved': len(quests),
        'unresolved_ids': unresolved,
        'quests': quests,
    }
    with open(out_file, 'w') as f:
        json.dump(out, f, indent=1)
    print(f"wrote {out_file}: {len(quests)} resolved, {len(unresolved)} unresolved, {len(ids)} total")

if __name__ == '__main__':
    main()
