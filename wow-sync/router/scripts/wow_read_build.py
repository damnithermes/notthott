#!/usr/bin/env python3
"""Build the derived wow_read.db façade from the static KB.

Not authority: every row carries source provenance. Trigram FTS gives exact
substring phrase matching with LIKE-equivalent results and much lower latency.
Default --if-changed is silent unless the KB or the campaign merge changed.
"""
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

# Repo root: NOTTHOTT_HOME wins, else this file's tree (scripts -> router ->
# wow-sync -> repo).
REPO_ROOT = Path(os.environ.get("NOTTHOTT_HOME")
                 or Path(__file__).resolve().parents[3])
sys.path.insert(0, str(REPO_ROOT / "wow-sync/databases/recipes/wow-forever-db"))
import db_paths  # noqa: E402

KB = db_paths.KB_DB
OUT = db_paths.READ_DB
TMP = OUT.with_suffix('.db.tmp')
# Objectives, required items, reputation and the chain are not in the KB: they
# come from the pfquest / questie-forever merge. It is a second dataset with its
# own age, so it is stamped separately and named on the page.
QUESTS_JSON = REPO_ROOT / 'wow-sync/databases/polestar/data/forever/quests.json'


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _load_quests(dst, src, built):
    """Objectives, requirements and the chain from the addon merge.

    The campaign merge carries what the client export does not: objective
    counts, required items, reputation, and the chain. Names are resolved
    against the KB here so a page never prints a bare id. A missing file is a
    named absence in the build meta, not a silent empty page.
    """
    meta = {'quests_json': str(QUESTS_JSON), 'quests_json_mtime': '0',
            'objectives_checked_at': '', 'quests_objectives': '0'}
    if not QUESTS_JSON.is_file():
        return meta
    mtime = QUESTS_JSON.stat().st_mtime
    meta['quests_json_mtime'] = repr(mtime)
    meta['objectives_checked_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                                  time.gmtime(mtime))
    data = json.loads(QUESTS_JSON.read_text(encoding='utf-8'))
    items = {row['id']: row['name'] for row in src.execute('select id, name from items')}
    npcs = {row['id']: row['name'] for row in src.execute('select id, name from npcs')}
    quests = {row['id']: row['name'] for row in src.execute('select id, name from quests')}
    try:
        factions = {str(row['faction_id']): row['name']
                    for row in src.execute('select faction_id, name from db2_factions')}
    except sqlite3.Error:
        factions = {}
    written = 0
    for key in sorted(data, key=lambda k: int(k)):
        row = data[key]
        quest_id = int(row.get('id') or key)
        for ordinal, objective in enumerate(row.get('objectives') or []):
            kind = objective.get('type')
            target = objective.get('id')
            name = objective.get('text') or ''
            if kind == 'item' and items.get(target):
                name = items[target]
            elif kind in ('kill', 'talk') and npcs.get(target):
                name = npcs[target]
            dst.execute('insert or replace into r_quest_objectives values '
                        '(?,?,?,?,?,?,?,?)',
                        (quest_id, ordinal, kind, target, name,
                         objective.get('count'), objective.get('text'), built))
            written += 1
        required = [{'id': rid, 'name': items.get(rid) or ''}
                    for rid in (row.get('requiredItems') or [])]
        reputation = []
        gain = row.get('reputation')
        if isinstance(gain, dict) and gain.get('faction') is not None:
            fid = str(gain.get('faction'))
            reputation = [{'id': gain.get('faction'),
                           'faction': factions.get(fid) or f'faction {fid}',
                           'value': gain.get('value')}]
        pre = [{'id': pid, 'name': quests.get(pid) or ''}
               for pid in (row.get('pre') or [])]
        following = []
        if isinstance(row.get('next'), int):
            following = [{'id': row['next'], 'name': quests.get(row['next']) or ''}]
        dst.execute('insert or replace into r_quest_detail values '
                    '(?,?,?,?,?,?,?,?,?,?)',
                    (quest_id, row.get('xp'), 1 if row.get('repeatable') else 0,
                     row.get('objectiveText'),
                     json.dumps(required, sort_keys=True),
                     json.dumps(reputation, sort_keys=True),
                     json.dumps(pre, sort_keys=True),
                     json.dumps(following, sort_keys=True),
                     json.dumps(sorted(row.get('source') or []), sort_keys=True),
                     built))
    meta['quests_objectives'] = str(written)
    return meta


def main():
    force = '--force' in sys.argv[1:]
    mtime = KB.stat().st_mtime
    objectives_mtime = QUESTS_JSON.stat().st_mtime if QUESTS_JSON.is_file() else 0.0
    if OUT.exists() and not force:
        con = sqlite3.connect(f'file:{OUT}?mode=ro', uri=True)
        stored = dict(con.execute('SELECT key, value FROM read_model_meta').fetchall())
        con.close()
        if (stored.get('source_mtime')
                and abs(float(stored['source_mtime']) - mtime) < 0.001
                and stored.get('quests_json_mtime')
                and abs(float(stored['quests_json_mtime']) - objectives_mtime) < 0.001):
            return 0
    if TMP.exists():
        TMP.unlink()
    src = sqlite3.connect(f'file:{KB}?mode=ro', uri=True)
    src.row_factory = sqlite3.Row
    dst = sqlite3.connect(TMP)
    built = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    digest = sha(KB)
    dst.executescript('''
    CREATE TABLE read_model_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE r_quests(id INTEGER PRIMARY KEY,name TEXT,quest_level INTEGER,
      required_level INTEGER,faction TEXT,zone TEXT,start_npc TEXT,end_npc TEXT,
      wowhead TEXT,source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT);
    CREATE TABLE r_items(id INTEGER PRIMARY KEY,name TEXT,item_class TEXT,quality INTEGER,
      sell_price_copper INTEGER,starts_quest INTEGER,wowhead TEXT,
      source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT);
    CREATE TABLE r_npcs(id INTEGER PRIMARY KEY,name TEXT,zone TEXT,faction TEXT,
      source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT);
    CREATE TABLE r_quest_objectives(quest_id INTEGER NOT NULL,ordinal INTEGER NOT NULL,
      kind TEXT,target_id INTEGER,target_name TEXT,count INTEGER,text TEXT,built_at TEXT,
      PRIMARY KEY(quest_id,ordinal));
    CREATE TABLE r_quest_rewards(quest_id INTEGER NOT NULL,item_id INTEGER NOT NULL,
      name TEXT,effect TEXT,built_at TEXT,PRIMARY KEY(quest_id,item_id));
    CREATE TABLE r_quest_detail(quest_id INTEGER PRIMARY KEY,xp INTEGER,repeatable INTEGER,
      objective_text TEXT,required_items TEXT,reputation TEXT,pre TEXT,next TEXT,
      source TEXT,built_at TEXT);
    CREATE VIRTUAL TABLE quests_fts USING fts5(name, tokenize='trigram', content='');
    CREATE VIRTUAL TABLE items_fts USING fts5(name, tokenize='trigram', content='');
    CREATE VIRTUAL TABLE npcs_fts USING fts5(name, tokenize='trigram', content='');
    CREATE VIEW v_quests AS SELECT id,name,quest_level,required_level,faction,zone,
      start_npc,end_npc,wowhead,source_db,source_table,source_id,built_at FROM r_quests;
    CREATE VIEW v_items AS SELECT id,name,item_class,quality,sell_price_copper,
      starts_quest,wowhead,source_db,source_table,source_id,built_at FROM r_items;
    CREATE VIEW v_npcs AS SELECT id,name,zone,faction,source_db,source_table,
      source_id,built_at FROM r_npcs;
    CREATE INDEX ix_r_quests_zone ON r_quests(zone);
    CREATE INDEX ix_r_items_class ON r_items(item_class);
    CREATE INDEX ix_r_npcs_zone ON r_npcs(zone);
    ''')
    for row in src.execute('select * from quests'):
        dst.execute('insert into r_quests values (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['quest_level'], row['required_level'],
                     row['faction'], row['zone'], row['start_npc'], row['end_npc'],
                     row['wowhead'], 'wow_forever.db', 'quests', row['id'], built))
        dst.execute('insert into quests_fts(rowid,name) values (?,?)', (row['id'], row['name']))
    for row in src.execute('select * from items'):
        dst.execute('insert into r_items values (?,?,?,?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['item_class'], row['quality'],
                     row['sell_price_copper'], row['starts_quest'], row['wowhead'],
                     'wow_forever.db', 'items', row['id'], built))
        dst.execute('insert into items_fts(rowid,name) values (?,?)', (row['id'], row['name']))
    for row in src.execute('select * from npcs'):
        dst.execute('insert into r_npcs values (?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['zone'], row['faction'],
                     'wow_forever.db', 'npcs', row['id'], built))
        dst.execute('insert into npcs_fts(rowid,name) values (?,?)', (row['id'], row['name']))

    # Rewards: the KB already knows which quest hands out which item. The
    # join is on item_sources, where kind='quest' stores the quest id in
    # source_id and the quest name in name.
    for row in src.execute(
            "select s.item_id as item_id, s.source_id as quest_id, i.name as name, "
            "i.effects as effect from item_sources s join items i on i.id = s.item_id "
            "where s.kind = 'quest' order by s.source_id, i.name collate nocase, s.item_id"):
        dst.execute('insert or ignore into r_quest_rewards values (?,?,?,?,?)',
                    (row['quest_id'], row['item_id'], row['name'], row['effect'], built))

    quests_meta = _load_quests(dst, src, built)

    counts = {
        'quests': dst.execute('select count(*) from r_quests').fetchone()[0],
        'items': dst.execute('select count(*) from r_items').fetchone()[0],
        'npcs': dst.execute('select count(*) from r_npcs').fetchone()[0],
        'objectives': dst.execute('select count(*) from r_quest_objectives').fetchone()[0],
        'rewards': dst.execute('select count(*) from r_quest_rewards').fetchone()[0],
    }
    for key, value in [
        ('built_at', built), ('source_db', str(KB)), ('source_mtime', str(mtime)),
        ('source_sha256', digest), ('counts', json.dumps(counts, sort_keys=True)),
        ('build', src.execute("select value from meta where key = 'build'").fetchone()[0]),
        ('quests_json', quests_meta['quests_json']),
        ('quests_json_mtime', quests_meta['quests_json_mtime']),
        ('objectives_checked_at', quests_meta['objectives_checked_at']),
    ]:
        dst.execute('insert into read_model_meta values (?,?)', (key, value))
    dst.commit()
    src.close(); dst.close()
    os.replace(TMP, OUT)
    print(f'WOW_READ_BUILD OK built_at={built} counts={counts}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
