#!/usr/bin/env python3
"""Build the derived wow_read.db façade from the static KB.

Not authority: every row carries source provenance. Trigram FTS gives exact
substring phrase matching with LIKE-equivalent results and much lower latency.
Default --if-changed is silent unless the KB mtime changed.
"""
import hashlib
import os
import sqlite3
import sys
import time
from pathlib import Path

# Repo root: WOW_FOREVER_HOME wins, else this file's tree (scripts -> router ->
# wow-sync -> repo).
REPO_ROOT = Path(os.environ.get("WOW_FOREVER_HOME")
                 or Path(__file__).resolve().parents[3])
sys.path.insert(0, str(REPO_ROOT / "wow-sync/databases/recipes/wow-forever-db"))
import db_paths  # noqa: E402

KB = db_paths.KB_DB
OUT = db_paths.READ_DB
TMP = OUT.with_suffix('.db.tmp')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def main():
    force = '--force' in sys.argv[1:]
    mtime = KB.stat().st_mtime
    if OUT.exists() and not force:
        con = sqlite3.connect(f'file:{OUT}?mode=ro', uri=True)
        row = con.execute(
            "SELECT value FROM read_model_meta WHERE key='source_mtime'"
        ).fetchone()
        con.close()
        if row and abs(float(row[0]) - mtime) < 0.001:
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
    counts = {
        'quests': dst.execute('select count(*) from r_quests').fetchone()[0],
        'items': dst.execute('select count(*) from r_items').fetchone()[0],
        'npcs': dst.execute('select count(*) from r_npcs').fetchone()[0],
    }
    for key, value in [
        ('built_at', built), ('source_db', str(KB)), ('source_mtime', str(mtime)),
        ('source_sha256', digest), ('counts', str(counts)),
    ]:
        dst.execute('insert into read_model_meta values (?,?)', (key, value))
    dst.commit()
    src.close(); dst.close()
    os.replace(TMP, OUT)
    print(f'WOW_READ_BUILD OK built_at={built} counts={counts}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
