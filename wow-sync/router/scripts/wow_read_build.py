#!/usr/bin/env python3
"""Build the derived wow_read.db façade from the static KB.

Not authority: every row carries source provenance. Trigram FTS gives exact
substring phrase matching with LIKE-equivalent results and much lower latency.
Default --if-changed is silent unless one of the four inputs changed, and it
tests that by content hash (the KB, the quest merge, the entity index, the quest
facts) rather than mtime: a re-copy resets mtime without changing a byte.
"""
import hashlib
import json
import os
import shutil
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
#
# The merge also carries 2,024 quests the KB never had (the KB is a strict
# subset: `wow-sync/router/recipes/quest-id-triage.md`). Those rows are added to
# r_quests here, stamped `source_db = quests.json` — never as a KB row the KB
# never held.
QUESTS_JSON = REPO_ROOT / 'wow-sync/databases/polestar/data/forever/quests.json'
# Polestar's Forever snapshot also carries the names behind a giver id, and the
# addon DB carries the start/end links the merge leaves empty. Reading either
# from wow-leveling would reach into a neighbour module, so `quest_entities.py`
# copies exactly those facts into this module's polestar data folder, with each
# input hashed. It is a name and giver authority only; the quest row itself
# still comes from the KB or the merge, and both are stamped.
QUEST_ENTITIES = (REPO_ROOT / 'wow-sync/databases/polestar/data/forever'
                  / 'quest-entities.json')
# The client's own quest record: flavour text, completion log, flags and the
# item a quest hands over. Neither the KB nor the merge carries any of them, so
# `quest_client_facts.py` copies them out of the Efficient Games cache export
# (CC BY 4.0) into this module's data folder. The client outranks both, per
# AGENTS.md: where it disagrees with the merge, the client's value is stored and
# the merge's is recorded as stale on the row.
QUEST_FACTS = (REPO_ROOT / 'wow-sync/databases/polestar/data/forever'
               / 'quest-facts.json')

# A placeholder title is not content. The merge carries 126 of them; they must
# never gain a page, because a page titled `<NYI> ...` would look like coverage.
# `<TEST>` is the 126th: id 241, "<TEST> HEY MISTER WILSON!".
PLACEHOLDER_MARKERS = ('<unused>', '<nyi>', '<txt>', '[deprecated]', '<test>')
PLACEHOLDER_PHRASES = ('do not use',)


def placeholder_title(title):
    """True when the title is a marker, deprecated stub or test row.

    Matching is on the marker anywhere in the title: the merge writes
    `<NYI> <TXT> ...` and `<UNUSED>Infused Bandages` as well as bare markers.
    """
    low = (title or '').strip().lower()
    return (any(marker in low for marker in PLACEHOLDER_MARKERS)
            or any(phrase in low for phrase in PLACEHOLDER_PHRASES))


def _load_entities():
    """(names, links) from the committed index; empty when it is absent."""
    if not QUEST_ENTITIES.is_file():
        return {'npc': {}, 'object': {}, 'item': {}}, {}
    document = json.loads(QUEST_ENTITIES.read_text(encoding='utf-8'))
    names = {kind: {int(ident): name for ident, name in found.items()}
             for kind, found in (document.get('names') or {}).items()}
    links = {int(quest_id): entry
             for quest_id, entry in (document.get('links') or {}).items()}
    return names, links


def _load_client_facts():
    """(facts by quest id, provenance) from the copied client index.

    A missing index is an absence the build meta names, not a failed build: CI
    has no client cache and the read model must still serve every quest the KB
    and the merge hold.

    Format 2 ranks sources (installed client, then snapshots, then the server
    dump) and picks per field, so each record names the source that supplied it
    and may carry the loser of a disagreement in `stale`. Format 1 had one
    source for the whole file; it is still read so an older index does not
    break a build.
    """
    if not QUEST_FACTS.is_file():
        return {}, {}
    document = json.loads(QUEST_FACTS.read_text(encoding='utf-8'))
    facts = {int(quest_id): entry
             for quest_id, entry in (document.get('quests') or {}).items()}
    sources = document.get('sources') or {}
    if not isinstance(sources, dict):
        return facts, {}
    # The file's own "client of record": the newest client/snapshot source,
    # used only for the meta line. Each row carries its own source.
    builds = [meta.get('build') or '' for name, meta in sources.items()
              if name.startswith(('client/', 'snapshot/')) and meta.get('build')]
    installed = [meta.get('build') or '' for name, meta in sources.items()
                 if name.startswith('client/') and meta.get('build')]
    attribution = ''
    for name, meta in sources.items():
        if name.startswith('client/'):
            attribution = meta.get('attribution') or ''
            break
    return facts, {'build': (installed or builds or [''])[0],
                   'attribution': attribution or 'Efficient Games, CC BY 4.0',
                   'sources': sources,
                   'scope': document.get('scope') or {}}


def _words(text):
    """Whitespace-normalised text, for deciding whether two sources conflict."""
    return ' '.join((text or '').split())


def _resolved_names(entries, kind, maps):
    """Comma-joined names for one start/end kind, or None when none resolve."""
    names = []
    for entry in entries or []:
        name = maps.get(kind, {}).get(int(entry))
        if name and name not in names:
            names.append(name)
    return ', '.join(names) or None


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _load_quests(dst, src, built):
    """Union the campaign merge into r_quests, then its detail and objectives.

    The KB is a strict subset of the merge. A quest the KB never held keeps
    `source_db = quests.json` on its r_quests row, so the page can say where it
    came from; objectives, required items, reputation and the chain are stamped
    with the merge's own age. Giver and ender names are resolved against the KB
    first, then Polestar's Forever DB, because the custom-band ids are absent
    from both the KB and the client export.

    A missing file is a named absence in the build meta, not a silent empty
    page. Placeholder titles (`<UNUSED>`, `<NYI>`, `<TXT>`, `[DEPRECATED]`,
    `<TEST>`, "do not use") never become r_quests rows: they are not content.
    """
    meta = {'quests_json': str(QUESTS_JSON), 'quests_json_mtime': '0',
            'quests_json_sha256': '', 'quests_json_rows': '0',
            'quests_json_placeholders': '0', 'objectives_checked_at': '',
            'quests_objectives': '0', 'quest_entities': str(QUEST_ENTITIES),
            'quest_entities_mtime': '0', 'quest_entities_sha256': '',
            'quest_entities_starters': '0', 'quest_facts': str(QUEST_FACTS),
            'quest_facts_mtime': '0', 'quest_facts_sha256': '',
            'quest_facts_rows': '0', 'client_build': '',
            'client_attribution': ''}
    if QUEST_ENTITIES.is_file():
        stamp = QUEST_ENTITIES.stat().st_mtime
        meta['quest_entities_mtime'] = repr(stamp)
        meta['quest_entities_sha256'] = sha(QUEST_ENTITIES)
    client, client_meta = _load_client_facts()
    if QUEST_FACTS.is_file():
        meta['quest_facts_mtime'] = repr(QUEST_FACTS.stat().st_mtime)
        meta['quest_facts_sha256'] = sha(QUEST_FACTS)
    meta['quest_facts_rows'] = str(len(client))
    meta['client_build'] = client_meta.get('build', '')
    meta['client_attribution'] = client_meta.get('attribution', '')
    if not QUESTS_JSON.is_file():
        return meta
    mtime = QUESTS_JSON.stat().st_mtime
    meta['quests_json_mtime'] = repr(mtime)
    meta['quests_json_sha256'] = sha(QUESTS_JSON)
    meta['objectives_checked_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                                  time.gmtime(mtime))
    data = json.loads(QUESTS_JSON.read_text(encoding='utf-8'))
    maps, links = _load_entities()
    for kind in ('npc', 'object', 'item'):
        maps.setdefault(kind, {})
    area_names = {row['area_id']: row['name']
                  for row in src.execute('select area_id, name from db2_areas')}
    maps['npc'] = {**maps['npc'],
                   **{row['id']: row['name'] for row in
                      src.execute('select id, name from npcs')}}
    maps['item'] = {**maps['item'],
                    **{row['id']: row['name'] for row in
                       src.execute('select id, name from items')}}
    kb_quests = {row['id']: row['name']
                 for row in src.execute('select id, name from quests')}
    try:
        factions = {str(row['faction_id']): row['name']
                    for row in src.execute('select faction_id, name from db2_factions')}
    except sqlite3.Error:
        factions = {}

    def zone_name(row):
        for field in ('area', 'zone'):
            value = row.get(field)
            if value is not None and area_names.get(str(value)):
                return area_names[str(value)]
        return None

    def giver(row, entity_links, field):
        """Names from the merge's own start/end block, else the index links.

        The merge leaves the block empty for some custom quests (96335) and
        carries ids the KB and the client cannot name for others; the committed
        entity index supplies both.
        """
        block = row.get(field) or {}
        parts = []
        for kind in ('npc', 'object', 'item'):
            name = _resolved_names(block.get(kind), kind, maps)
            if name:
                parts.append(name)
        if not parts:
            ids = (entity_links.get(int(row.get('id') or 0)) or {}).get(field) or []
            by_kind = {}
            for kind, target in ids:
                by_kind.setdefault(kind, []).append(target)
            for kind in ('npc', 'object', 'item'):
                name = _resolved_names(by_kind.get(kind), kind, maps)
                if name:
                    parts.append(name)
        return ', '.join(parts) or None

    # The union first: a quest name from either source resolves a chain link
    # below, so an imported quest is not a bare id in someone else's page.
    names = dict(kb_quests)
    imported = placeholders = from_db_links = 0
    for key in sorted(data, key=lambda k: int(k)):
        row = data[key]
        quest_id = int(row.get('id') or key)
        title = row.get('title')
        if not title:
            continue
        if quest_id in kb_quests:
            continue
        if placeholder_title(title):
            placeholders += 1
            continue
        start_npc = giver(row, links, 'start')
        end_npc = giver(row, links, 'end')
        start_block = row.get('start') or {}
        if (start_npc and not any(start_block.get(kind)
                                  for kind in ('npc', 'object', 'item'))):
            from_db_links += 1
        dst.execute('insert into r_quests values (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (quest_id, title, row.get('level'), row.get('minLevel'),
                     None, zone_name(row), start_npc, end_npc, None,
                     'quests.json', 'quests', quest_id, built))
        dst.execute('insert into quests_fts(rowid,name) values (?,?)',
                    (quest_id, title))
        names[quest_id] = title
        imported += 1
    meta['quests_json_rows'] = str(imported)
    meta['quests_json_placeholders'] = str(placeholders)
    meta['quest_entities_starters'] = str(from_db_links)

    written = 0
    for key in sorted(data, key=lambda k: int(k)):
        row = data[key]
        quest_id = int(row.get('id') or key)
        for ordinal, objective in enumerate(row.get('objectives') or []):
            kind = objective.get('type')
            target = objective.get('id')
            name = objective.get('text') or ''
            if kind == 'item' and maps['item'].get(target):
                name = maps['item'][target]
            elif kind in ('kill', 'talk') and maps['npc'].get(target):
                name = maps['npc'][target]
            dst.execute('insert or replace into r_quest_objectives values '
                        '(?,?,?,?,?,?,?,?)',
                        (quest_id, ordinal, kind, target, name,
                         objective.get('count'), objective.get('text'), built))
            written += 1
        required = [{'id': rid, 'name': maps['item'].get(rid) or ''}
                    for rid in (row.get('requiredItems') or [])]
        reputation = []
        gain = row.get('reputation')
        if isinstance(gain, dict) and gain.get('faction') is not None:
            fid = str(gain.get('faction'))
            reputation = [{'id': gain.get('faction'),
                           'faction': factions.get(fid) or f'faction {fid}',
                           'value': gain.get('value')}]
        pre = [{'id': pid, 'name': names.get(pid) or ''}
               for pid in (row.get('pre') or [])]
        following = []
        if isinstance(row.get('next'), int):
            following = [{'id': row['next'], 'name': names.get(row['next']) or ''}]
        # The client's quest record outranks the merge for the objective's
        # wording (AGENTS.md: the installed game files come first). When both
        # carry one and they say different things, the client's text is stored
        # and the merge's is kept on the row as stale, not dropped.
        facts = client.get(quest_id) or {}
        objective_text = row.get('objectiveText')
        stale = {}
        if facts.get('objectives_text'):
            if (objective_text
                    and _words(objective_text) != _words(facts['objectives_text'])):
                stale['objective_text'] = objective_text
            objective_text = facts['objectives_text']
        # A disagreement the index resolved is carried too: the page quotes the
        # loser beside the winner rather than dropping it.
        for field, value in (facts.get('stale') or {}).items():
            stale.setdefault(field, value)
        source_id = facts.get('source') or ''
        source_meta = (client_meta.get('sources') or {}).get(source_id) or {}
        # `client_build` is only for a client/snapshot record; the world dump is
        # a third-party export and never claims to be the client.
        source_build = (source_meta.get('build')
                        if source_id.startswith(('client/', 'snapshot/')) else None)
        dst.execute('insert or replace into r_quest_detail values '
                    '(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (quest_id, row.get('xp'), 1 if row.get('repeatable') else 0,
                     objective_text,
                     json.dumps(required, sort_keys=True),
                     json.dumps(reputation, sort_keys=True),
                     json.dumps(pre, sort_keys=True),
                     json.dumps(following, sort_keys=True),
                     json.dumps(sorted(row.get('source') or []), sort_keys=True),
                     built,
                     facts.get('description'),
                     facts.get('completion_text'),
                     facts.get('flags'),
                     json.dumps(facts.get('provided') or [], sort_keys=True),
                     source_build if facts else None,
                     json.dumps(stale, sort_keys=True) if stale else None,
                     source_id or None))
    meta['quests_objectives'] = str(written)
    return meta


GROUP_OF = {
    'r_quests': 'quests', 'r_quest_objectives': 'quests',
    'r_quest_rewards': 'quests', 'r_quest_detail': 'quests',
    'quests_fts': 'quests',
    'r_items': 'items', 'items_fts': 'items',
    'r_npcs': 'npcs', 'npcs_fts': 'npcs',
}
GROUPS = ('quests', 'items', 'npcs')
TABLE_OF_GROUP = {
    'quests': ('r_quests', 'r_quest_objectives', 'r_quest_rewards',
               'r_quest_detail', 'quests_fts'),
    'items': ('r_items', 'items_fts'),
    'npcs': ('r_npcs', 'npcs_fts'),
}


def table_selection(argv):
    """The read-model groups `--tables` names, or every group when absent.

    A hotfix changes one table, not the model: rebuilding all of it would
    refresh rows nobody's evidence moved and restamp them as if it had. A group
    is the smallest honest unit (a quest row and its objectives, rewards and
    detail are written by the same pass); an unknown name is a usage error, not
    a silently ignored table.
    """
    raw = None
    for index, arg in enumerate(argv):
        if arg == '--tables' and index + 1 < len(argv):
            raw = argv[index + 1]
        elif arg.startswith('--tables='):
            raw = arg.split('=', 1)[1]
    if raw is None:
        return set(GROUPS)
    groups = set()
    for name in raw.split(','):
        name = name.strip()
        if not name:
            continue
        if name in GROUPS:
            groups.add(name)
            continue
        group = GROUP_OF.get(name)
        if group is None:
            raise SystemExit(
                f'--tables {name}: not a read-model table '
                f'(groups: {", ".join(GROUPS)}; tables: '
                f'{", ".join(sorted(GROUP_OF))})')
        groups.add(group)
    return groups or set(GROUPS)


def clear_group(dst, group):
    """Empty one group in a copied model so only that group is rewritten."""
    for table in TABLE_OF_GROUP[group]:
        if table.endswith('_fts'):
            dst.execute(f'DROP TABLE IF EXISTS {table}')
            name = table.split('_')[0]
            dst.execute(f"CREATE VIRTUAL TABLE {table} USING fts5("
                        f"name, tokenize='trigram', content='')")
            continue
        dst.execute(f'DELETE FROM {table}')


def main():
    force = '--force' in sys.argv[1:]
    groups = table_selection(sys.argv[1:])
    partial = groups != set(GROUPS)
    if partial and not OUT.exists():
        # A first build has nothing to preserve; write every group.
        groups, partial = set(GROUPS), False
    mtime = KB.stat().st_mtime
    digest = sha(KB)
    objectives_sha = sha(QUESTS_JSON) if QUESTS_JSON.is_file() else ''
    entities_sha = sha(QUEST_ENTITIES) if QUEST_ENTITIES.is_file() else ''
    facts_sha = sha(QUEST_FACTS) if QUEST_FACTS.is_file() else ''
    objectives_mtime = QUESTS_JSON.stat().st_mtime if QUESTS_JSON.is_file() else 0.0
    entities_mtime = (QUEST_ENTITIES.stat().st_mtime
                      if QUEST_ENTITIES.is_file() else 0.0)
    if OUT.exists() and not force and not partial:
        con = sqlite3.connect(f'file:{OUT}?mode=ro', uri=True)
        stored = dict(con.execute('SELECT key, value FROM read_model_meta').fetchall())
        con.close()
        # Both gates are content, not clock: a re-copy resets mtime without
        # changing a byte, and a model stamped before the hashes existed carries
        # neither. A partial rebuild never no-ops — it has to write the groups
        # it was named, leaving the rest stamped with the evidence they were
        # built from. A full build whose stamps disagree rebuilds exactly once.
        hashed = (stored.get('source_sha256') == digest
                  and stored.get('quests_json_sha256') == objectives_sha
                  and stored.get('quest_entities_sha256') == entities_sha
                  and stored.get('quest_facts_sha256') == facts_sha)
        stamped = (stored.get('source_mtime')
                   and abs(float(stored['source_mtime']) - mtime) < 0.001
                   and stored.get('quests_json_mtime')
                   and abs(float(stored['quests_json_mtime']) - objectives_mtime) < 0.001
                   and stored.get('quest_entities_mtime')
                   and abs(float(stored['quest_entities_mtime']) - entities_mtime) < 0.001)
        if hashed or stamped:
            return 0
    if TMP.exists():
        TMP.unlink()
    src = sqlite3.connect(f'file:{KB}?mode=ro', uri=True)
    src.row_factory = sqlite3.Row
    built = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    digest = sha(KB)
    if partial and OUT.exists():
        # Only the groups a caller named are rewritten; every other row keeps
        # the evidence it was built from, and the metadata below says which.
        shutil.copy2(OUT, TMP)
    dst = sqlite3.connect(TMP)
    if not (partial and OUT.exists()):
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
      source TEXT,built_at TEXT,
      -- The client's own quest record. description/completion_text are its
      -- prose, flags is its quest flags (bit 3 is "sharable"), provided_items
      -- are the objective items the quest also hands over, and stale holds a
      -- merge value the client's record displaced.
      description TEXT,completion_text TEXT,flags INTEGER,provided_items TEXT,
      client_build TEXT,stale TEXT,
      -- facts_source names the ranked source that supplied this row's record:
      -- client/<build>, snapshot/<build>, or server/<dump file>. client_build
      -- is set only for the first two; the world dump is a third-party export.
      facts_source TEXT);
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
    else:
        for group in sorted(groups):
            clear_group(dst, group)
    if 'quests' in groups:
      for row in src.execute('select * from quests'):
        dst.execute('insert into r_quests values (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['quest_level'], row['required_level'],
                     row['faction'], row['zone'], row['start_npc'], row['end_npc'],
                     row['wowhead'], 'wow_forever.db', 'quests', row['id'], built))
        dst.execute('insert into quests_fts(rowid,name) values (?,?)', (row['id'], row['name']))
    if 'items' in groups:
      for row in src.execute('select * from items'):
        dst.execute('insert into r_items values (?,?,?,?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['item_class'], row['quality'],
                     row['sell_price_copper'], row['starts_quest'], row['wowhead'],
                     'wow_forever.db', 'items', row['id'], built))
        dst.execute('insert into items_fts(rowid,name) values (?,?)', (row['id'], row['name']))
    if 'npcs' in groups:
      for row in src.execute('select * from npcs'):
        dst.execute('insert into r_npcs values (?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['zone'], row['faction'],
                     'wow_forever.db', 'npcs', row['id'], built))
        dst.execute('insert into npcs_fts(rowid,name) values (?,?)', (row['id'], row['name']))

    # Rewards: the KB already knows which quest hands out which item. The
    # join is on item_sources, where kind='quest' stores the quest id in
    # source_id and the quest name in name.
    if 'quests' in groups:
      for row in src.execute(
            "select s.item_id as item_id, s.source_id as quest_id, i.name as name, "
            "i.effects as effect from item_sources s join items i on i.id = s.item_id "
            "where s.kind = 'quest' order by s.source_id, i.name collate nocase, s.item_id"):
        dst.execute('insert or ignore into r_quest_rewards values (?,?,?,?,?)',
                    (row['quest_id'], row['item_id'], row['name'], row['effect'], built))

    quests_meta = _load_quests(dst, src, built) if 'quests' in groups else {}

    counts = {
        'quests': dst.execute('select count(*) from r_quests').fetchone()[0],
        'items': dst.execute('select count(*) from r_items').fetchone()[0],
        'npcs': dst.execute('select count(*) from r_npcs').fetchone()[0],
        'objectives': dst.execute('select count(*) from r_quest_objectives').fetchone()[0],
        'rewards': dst.execute('select count(*) from r_quest_rewards').fetchone()[0],
    }
    by_source = {row[0]: row[1] for row in dst.execute(
        'select source_db, count(*) from r_quests group by 1 order by 1')}
    pairs = [
        ('built_at', built), ('source_db', str(KB)), ('source_mtime', str(mtime)),
        ('source_sha256', digest), ('counts', json.dumps(counts, sort_keys=True)),
        ('build', src.execute("select value from meta where key = 'build'").fetchone()[0]),
        ('rebuilt_tables', json.dumps(sorted(groups))),
    ]
    if 'quests' in groups:
        pairs += [
        ('quests_json', quests_meta['quests_json']),
        ('quests_json_mtime', quests_meta['quests_json_mtime']),
        ('quests_json_sha256', quests_meta['quests_json_sha256']),
        ('quests_json_rows', quests_meta['quests_json_rows']),
        ('quests_json_placeholders', quests_meta['quests_json_placeholders']),
        ('quest_entities', quests_meta['quest_entities']),
        ('quest_entities_mtime', quests_meta['quest_entities_mtime']),
        ('quest_entities_sha256', quests_meta['quest_entities_sha256']),
        ('quest_entities_starters', quests_meta['quest_entities_starters']),
        ('quest_facts', quests_meta['quest_facts']),
        ('quest_facts_mtime', quests_meta['quest_facts_mtime']),
        ('quest_facts_sha256', quests_meta['quest_facts_sha256']),
        ('quest_facts_rows', quests_meta['quest_facts_rows']),
        ('client_build', quests_meta['client_build']),
        ('client_attribution', quests_meta['client_attribution']),
        ('quests_by_source', json.dumps(by_source, sort_keys=True)),
        ('objectives_checked_at', quests_meta['objectives_checked_at']),
        ]
    for key, value in pairs:
        dst.execute('insert or replace into read_model_meta values (?,?)', (key, value))
    dst.commit()
    src.close(); dst.close()
    os.replace(TMP, OUT)
    print(f'WOW_READ_BUILD OK built_at={built} counts={counts} '
          f'quests_by_source={by_source}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
