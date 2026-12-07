#!/usr/bin/env python3
"""Build the derived wow_read.db façade from the static KB.

Not authority: every row carries source provenance. Trigram FTS gives exact
substring phrase matching with LIKE-equivalent results and much lower latency.
Default --if-changed is silent unless one of the five inputs changed, and it
tests that by content hash (the KB, the quest merge, the entity index, the quest
facts, the pinned quest-only drop dataset) rather than mtime: a re-copy resets
mtime without changing a byte.
"""
import csv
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
# The vendor manifest pins the third-party clones. It is the contract this file
# reads instead of embedding a neighbour's path: `testing/portability.py` fails a
# module that names another module's `router/`, and a dataset's manifest is the
# documented way in (AGENTS.md).
VENDOR_MANIFEST = REPO_ROOT / 'vendor/MANIFEST.json'

# Per-item max durability. The client build carries `DurabilityCosts` and
# `DurabilityQuality` but no per-item max durability, so a repair cost cannot
# be computed from the client or the KB alone (wow-site/PAGE-PARITY.md). The
# column subset under `cmangos-item-durability-1.12.1/` is the CMaNGOS
# classic-db `item_template.MaxDurability` column reduced to facts (GPL-3.0;
# upstream, commit, dump sha256 and terms are in its `source.json` manifest,
# beside the neighbour sources). It is joined additively onto `r_items` as
# `max_durability`: a row the extract does not name keeps its `r_items` row
# with NULL there, never a removed row and never an invented value. The item
# page that turns the column into a repair cost lands separately; this build
# only carries the fact and stamps where it came from.
DURABILITY_DIR = (REPO_ROOT / 'wow-sync/databases/polestar/data/sources'
                  / 'cmangos-item-durability-1.12.1')
DURABILITY_CSV = DURABILITY_DIR / 'item_template_durability.csv'
DURABILITY_MANIFEST = DURABILITY_DIR / 'source.json'

# The quest-only drop overlay.
#
# `wow_forever.db`'s `item_sources` is built upstream (`gBlaku/wow-forever-kb`,
# `vmangos_loot.py`) with `if chance < 0: continue  # quest-only drop`. A
# negative `ChanceOrQuestChance` in the mangos schema means a quest-only drop,
# so every such row is discarded before the item enters the builder's map and
# the item gets no source record at all. 1,940 of the 2,837 distinct
# quest-objective items have zero `item_sources` rows because of it.
#
# The pinned polestar dataset normalises that sign (-80 becomes chance: 80) and
# still holds the rows. This overlay reads them into `wow_read.db` and never
# into `wow_forever.db`: the KB is a downloaded artifact that
# `wow_kb_refresh.py` replaces wholesale, so a row written into it dies at the
# next tick, and it is not ours to edit.
#
# Every overlay row carries the dataset, its version, its release and the
# sha256 of the file it came from. A row whose provenance cannot be printed is
# indistinguishable from a hand-entered one, so it is not allowed in: the
# columns are NOT NULL and the insert only runs once the hash is verified
# against the dataset's own `datapackage.json`.
#
# Scope is the quest-objective item set with no usable KB source, not the whole
# 38,105-row dataset. A whole-table import is a different decision with its own
# blast radius on the item and NPC pages.
OVERLAY_CLONE = 'polestar'
OVERLAY_DATASET = 'polestar'
OVERLAY_SOURCE_FILE = 'forever-db/data/item_source.jsonl'
OVERLAY_PACKAGE_FILE = 'forever-db/datapackage.json'
# The object table is a name authority only: the KB has no object rows, so a
# row found in an object would otherwise print as an unresolved id. It never
# contributes a source row of its own.
OVERLAY_NAME_FILE = 'forever-db/data/object.jsonl'
# The page's vocabulary. The dataset names what the target is; the page groups
# by what the rows mean to a visitor, so an npc is a drop, an object is found in
# the world, and a container item is opened.
OVERLAY_KIND = {'npc': 'drop', 'object': 'object', 'item': 'container'}
# A kind here is a source a visitor can act on. 'quest' is a reward and
# 'crafted' is a recipe output, so neither counts as a source this overlay can
# stand in for: an item with only those stays in the gap, and its page says so.
USEFUL_SOURCE_KINDS = ('drop', 'vendor', 'object', 'container')
OVERLAY_EXTRA = 'quest-only drop'

OVERLAY_DDL = '''
    CREATE TABLE item_source_overlay(
      item_id INTEGER NOT NULL,      -- the item the page is for
      kind TEXT NOT NULL,            -- page vocabulary: drop / object / container
      source_kind TEXT NOT NULL,     -- dataset vocabulary: npc / object / item
      source_id INTEGER NOT NULL,    -- the creature, object or container id
      name TEXT,                     -- resolved name; NULL is an honest absence
      zone TEXT, min_level INTEGER, max_level INTEGER,
      extra TEXT, chance REAL,       -- the dataset's value, sign already normalised
      dataset TEXT NOT NULL, dataset_version TEXT NOT NULL,
      dataset_release TEXT NOT NULL, dataset_commit TEXT NOT NULL,
      source_file TEXT NOT NULL, source_sha256 TEXT NOT NULL,
      built_at TEXT NOT NULL,
      PRIMARY KEY(item_id, source_kind, source_id));
    CREATE INDEX ix_item_source_overlay_item ON item_source_overlay(item_id);
'''

# The search index's two KB-only row tables. Spells and sets live in
# `wow_forever.db` and nowhere in the read model, while the FTS tables are
# contentless: a MATCH returns rowids and every selected column is NULL. The
# names therefore have to be mirrored here, in the same shape `r_items`,
# `r_quests` and `r_npcs` already have, so the search's rowid join has a row to
# join to. The ids are the tables' own text columns cast to integers; both are
# numeric and unique in the live KB, and a row whose id is not a number cannot
# be addressed by a route either, so it is skipped rather than invented.
SPELLS_DDL = '''
    CREATE TABLE r_spells(id INTEGER PRIMARY KEY, name TEXT, subtext TEXT,
      category_name TEXT, built_at TEXT);
'''
SETS_DDL = '''
    CREATE TABLE r_sets(id INTEGER PRIMARY KEY, name TEXT, profession TEXT,
      pieces INTEGER, built_at TEXT);
'''
SEARCH_GROUP_DDL = {'spells': SPELLS_DDL, 'sets': SETS_DDL}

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


def _int_id(raw):
    """A spell or set id as the integer its route takes, or None.

    The two tables store every id as text. SQLite silently refuses a text
    column against an integer parameter, and a non-numeric id has no page to
    link to, so an unreadable value is skipped rather than guessed at.
    """
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _piece_count(raw):
    """How many item ids one set records, or None when the list is unreadable.

    The column is a JSON array of item ids. An empty list is zero pieces; a
    value that is not an array is `None`, because "records no pieces" and
    "the list cannot be read" are different facts and the search row prints
    the count only when it knows it.
    """
    try:
        ids = json.loads(raw if raw else '[]')
    except (TypeError, ValueError):
        return None
    if not isinstance(ids, list):
        return None
    count = 0
    for value in ids:
        try:
            int(value)
        except (TypeError, ValueError):
            continue
        count += 1
    return count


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


def _load_durability():
    """(entry -> max durability, meta) from the CMaNGOS column subset.

    A missing extract is a named absence in the meta, not a failed build and
    not invented values: every `r_items` row is still written, with NULL
    `max_durability`. A present extract whose bytes are not the ones its own
    `source.json` manifest declares is corruption, and the build refuses
    rather than join values it cannot attribute (the overlay's rule).
    """
    meta = {'durability_extract': '', 'durability_sha256': '',
            'durability_rows': '0', 'durability_absent': '',
            'durability_licence': '', 'durability_upstream': ''}
    if not DURABILITY_CSV.is_file():
        meta['durability_absent'] = (
            f'no durability extract at {DURABILITY_CSV}')
        return {}, meta
    digest = sha(DURABILITY_CSV)
    declared = ''
    try:
        manifest = json.loads(DURABILITY_MANIFEST.read_text(encoding='utf-8'))
        declared = str(manifest.get('sha256') or '')
        meta['durability_licence'] = str(manifest.get('licence') or '')
        meta['durability_upstream'] = str(manifest.get('upstream') or '')
    except (OSError, ValueError):
        manifest = {}
    if declared and declared != digest:
        raise SystemExit(
            f'WOW_READ_BUILD FAIL: {DURABILITY_CSV} is sha256 {digest}, but '
            f'{DURABILITY_MANIFEST.name} declares {declared}. The durability '
            f'extract is corrupt; no max_durability is joined from it.')
    values = {}
    with DURABILITY_CSV.open(encoding='utf-8', newline='') as handle:
        for row in csv.DictReader(handle):
            entry = _int_or_none(row.get('entry'))
            durability = _int_or_none(row.get('MaxDurability'))
            if entry is None or durability is None or durability <= 0:
                continue
            values[entry] = durability
    meta.update(durability_extract=str(DURABILITY_CSV),
                durability_sha256=digest,
                durability_rows=str(len(values)))
    return values, meta


def require_max_durability(item_id, max_durability):
    """The item's max durability, or a refusal naming the missing field.

    The repair-cost consumer (landed separately) computes its price from this
    column; an item the extract does not name has no proven durability, so it
    gets this sentence instead of a number.
    """
    if max_durability is None:
        raise ValueError(
            f'item {int(item_id)}: missing field max_durability '
            f'(no CMaNGOS durability extract row); repair cost cannot be '
            f'computed')
    return int(max_durability)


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
        dst.execute('insert into r_quests values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (quest_id, title, row.get('level'), row.get('minLevel'),
                     None, zone_name(row), start_npc, end_npc, None,
                     'quests.json', 'quests', quest_id, built, None, None))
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


def _jsonl(path):
    """Every non-blank line of a jsonl file, parsed."""
    rows = []
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def overlay_stamp():
    """Where the pinned asset is and what it hashes to, or why there is none.

    Read before the no-op check so a re-pinned dataset rebuilds the model, and
    again by the loader: the same answer both times, with no second source of
    truth. The clone is located through `vendor/MANIFEST.json` (the pin is a
    manifest fact) or `WOW_POLESTAR_ROOT`, which is how a worktree or a test
    reaches a clone that is not beside the checkout.
    """
    stamp = {'root': None, 'asset': None, 'sha256': '', 'version': '',
             'release': '', 'commit': '', 'absent': ''}
    # The pin is a manifest fact, so its release and commit are read from there
    # even when the root comes from an override: a row's provenance names the
    # revision the manifest pins, never "a checkout somewhere".
    pin = None
    try:
        manifest = json.loads(VENDOR_MANIFEST.read_text(encoding='utf-8'))
        pin = next((clone for clone in manifest.get('clones') or []
                    if clone.get('name') == OVERLAY_CLONE), None)
    except (OSError, ValueError):
        if not os.environ.get('WOW_POLESTAR_ROOT'):
            stamp['absent'] = f'{VENDOR_MANIFEST.name} is unreadable'
            return stamp
    if pin is not None:
        stamp['release'] = pin.get('tag') or ''
        stamp['commit'] = pin.get('commit') or ''
    override = os.environ.get('WOW_POLESTAR_ROOT')
    if override:
        root = Path(override)
        if not root.is_dir():
            stamp['absent'] = f'WOW_POLESTAR_ROOT {root} is not a directory'
            return stamp
    elif pin is None:
        stamp['absent'] = f'no {OVERLAY_CLONE} clone in vendor/MANIFEST.json'
        return stamp
    else:
        root = (REPO_ROOT / (pin.get('path') or '')).resolve()
    asset = root / OVERLAY_SOURCE_FILE
    if not asset.is_file():
        stamp['absent'] = f'pinned {OVERLAY_CLONE} clone has no {OVERLAY_SOURCE_FILE}'
        return stamp
    stamp.update(root=root, asset=asset, sha256=sha(asset))
    try:
        package = json.loads((root / OVERLAY_PACKAGE_FILE)
                             .read_text(encoding='utf-8'))
        stamp['version'] = str(package.get('version') or '')
    except (OSError, ValueError):
        # The loader names the absence; the stamp only has to not claim a
        # version it could not read, or the no-op test would pass a rebuild.
        stamp['version'] = ''
    return stamp


def _overlay_package(stamp):
    """(version, declared sha256) from the dataset's own datapackage.json."""
    package = json.loads((stamp['root'] / OVERLAY_PACKAGE_FILE)
                         .read_text(encoding='utf-8'))
    resource = next((entry for entry in package.get('resources') or []
                     if entry.get('path', '').endswith('item_source.jsonl')),
                    None)
    declared = str((resource or {}).get('hash') or '')
    if declared.startswith('sha256:'):
        declared = declared[len('sha256:'):]
    return str(package.get('version') or ''), declared


def _load_item_source_overlay(dst, src, built, stamp):
    """Fill `item_source_overlay` with the quest-only drops the KB discards.

    The scope is computed here rather than read from the model: the objective
    items come from the quest merge (the same rows `r_quest_objectives` is built
    from) and the already-served items from the KB, so a partial rebuild of one
    table group does not need the other group to be rebuilt first.

    An absent clone or an unreadable package is a named absence: CI has no
    polestar checkout and the read model must still serve every other row. A
    present asset whose bytes are not the ones `datapackage.json` declares is
    not an absence, it is corruption, and the build refuses rather than import
    rows it cannot attribute.
    """
    meta = {'item_source_overlay': '', 'item_source_overlay_sha256': '',
            'item_source_overlay_version': '', 'item_source_overlay_release': '',
            'item_source_overlay_commit': '', 'item_source_overlay_rows': '0',
            'item_source_overlay_items': '0', 'item_source_overlay_scope': '0',
            'item_source_overlay_absent': ''}
    if stamp['absent']:
        meta['item_source_overlay_absent'] = stamp['absent']
        return meta
    if not QUESTS_JSON.is_file():
        meta['item_source_overlay_absent'] = ('no quest merge, so no objective '
                                              'set to scope the overlay to')
        return meta
    try:
        version, declared = _overlay_package(stamp)
    except (OSError, ValueError):
        meta['item_source_overlay_absent'] = (
            f'{OVERLAY_PACKAGE_FILE} is unreadable')
        return meta
    if not declared:
        meta['item_source_overlay_absent'] = (
            f'{OVERLAY_PACKAGE_FILE} declares no sha256 for '
            f'{OVERLAY_SOURCE_FILE}')
        return meta
    if declared != stamp['sha256']:
        raise SystemExit(
            f'WOW_READ_BUILD FAIL: {stamp["asset"]} is sha256 '
            f'{stamp["sha256"]}, but {OVERLAY_PACKAGE_FILE} declares '
            f'{declared}. The pinned dataset is corrupt; no overlay row is '
            f'imported from it.')
    meta.update(item_source_overlay=str(stamp['asset']),
                item_source_overlay_sha256=stamp['sha256'],
                item_source_overlay_version=version,
                item_source_overlay_release=stamp['release'],
                item_source_overlay_commit=stamp['commit'])

    objectives = set()
    for row in json.loads(QUESTS_JSON.read_text(encoding='utf-8')).values():
        for objective in row.get('objectives') or []:
            if objective.get('type') == 'item' and objective.get('id') is not None:
                objectives.add(int(objective['id']))
    served = {row[0] for row in src.execute(
        'select distinct item_id from item_sources where kind in (%s)'
        % ','.join('?' * len(USEFUL_SOURCE_KINDS)), USEFUL_SOURCE_KINDS)}
    scope = objectives - served
    meta['item_source_overlay_scope'] = str(len(scope))

    npcs = {row['id']: row for row in src.execute(
        'select id, name, zone, min_level, max_level from npcs')}
    items = {row['id']: row['name'] for row in src.execute(
        "select id, name from items where name is not null and name <> ''")}
    objects = {}
    name_file = stamp['root'] / OVERLAY_NAME_FILE
    if name_file.is_file():
        for row in _jsonl(name_file):
            if row.get('id') is not None and row.get('name'):
                objects[int(row['id'])] = row['name']

    covered = set()
    rows = 0
    for row in _jsonl(stamp['asset']):
        item_id = row.get('item')
        kind = row.get('kind')
        target = row.get('id')
        if item_id is None or target is None:
            continue
        item_id, target = int(item_id), int(target)
        if item_id not in scope or kind not in OVERLAY_KIND:
            continue
        name = zone = low = high = None
        if kind == 'npc':
            found = npcs.get(target)
            if found:
                name, zone = found['name'], found['zone']
                low, high = found['min_level'], found['max_level']
        elif kind == 'object':
            name = objects.get(target)
        else:
            name = items.get(target)
        dst.execute('insert or replace into item_source_overlay values '
                    '(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (item_id, OVERLAY_KIND[kind], kind, target, name, zone,
                     low, high, OVERLAY_EXTRA, row.get('chance'),
                     OVERLAY_DATASET, version, stamp['release'],
                     stamp['commit'], OVERLAY_SOURCE_FILE, stamp['sha256'],
                     built))
        covered.add(item_id)
        rows += 1
    meta['item_source_overlay_rows'] = str(rows)
    meta['item_source_overlay_items'] = str(len(covered))
    return meta


GROUP_OF = {
    'r_quests': 'quests', 'r_quest_objectives': 'quests',
    'r_quest_rewards': 'quests', 'r_quest_detail': 'quests',
    'quests_fts': 'quests',
    'r_items': 'items', 'items_fts': 'items', 'item_source_overlay': 'items',
    'r_npcs': 'npcs', 'npcs_fts': 'npcs',
    'r_spells': 'spells', 'spells_fts': 'spells',
    'r_sets': 'sets', 'sets_fts': 'sets',
}
GROUPS = ('quests', 'items', 'npcs', 'spells', 'sets')
TABLE_OF_GROUP = {
    'quests': ('r_quests', 'r_quest_objectives', 'r_quest_rewards',
               'r_quest_detail', 'quests_fts'),
    'items': ('r_items', 'items_fts', 'item_source_overlay'),
    'npcs': ('r_npcs', 'npcs_fts'),
    'spells': ('r_spells', 'spells_fts'),
    'sets': ('r_sets', 'sets_fts'),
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
    if group in SEARCH_GROUP_DDL:
        # A model built before these tables existed has neither the row table
        # nor the index, and `DELETE FROM` would fail on the absent one. Drop
        # and recreate both, the way the overlay does.
        table = 'r_' + group[:-1]
        index = group + '_fts'
        dst.execute(f'DROP TABLE IF EXISTS {index}')
        dst.execute(f"CREATE VIRTUAL TABLE {index} USING fts5("
                    f"name, tokenize='trigram', content='')")
        dst.execute(f'DROP TABLE IF EXISTS {table}')
        dst.executescript(SEARCH_GROUP_DDL[group])
        return
    for table in TABLE_OF_GROUP[group]:
        if table.endswith('_fts'):
            dst.execute(f'DROP TABLE IF EXISTS {table}')
            name = table.split('_')[0]
            dst.execute(f"CREATE VIRTUAL TABLE {table} USING fts5("
                        f"name, tokenize='trigram', content='')")
            continue
        if table == 'item_source_overlay':
            # The overlay's shape belongs to this file, and a model built before
            # the table existed has none. Drop and recreate rather than assume.
            dst.execute('DROP TABLE IF EXISTS item_source_overlay')
            dst.executescript(OVERLAY_DDL)
            continue
        dst.execute(f'DELETE FROM {table}')


def _ensure_search_tables(dst):
    """Create the spelling and set tables in a model that predates them.

    A partial rebuild copies the existing model and rewrites one group; if that
    copy was built before these tables existed, the counts and the `--tables`
    path would meet missing tables. `IF NOT EXISTS` is the whole fix, and on a
    full build the DDL already created them.
    """
    dst.execute('CREATE TABLE IF NOT EXISTS r_spells(id INTEGER PRIMARY KEY, '
                'name TEXT, subtext TEXT, category_name TEXT, built_at TEXT)')
    dst.execute('CREATE TABLE IF NOT EXISTS r_sets(id INTEGER PRIMARY KEY, '
                'name TEXT, profession TEXT, pieces INTEGER, built_at TEXT)')
    for index in ('spells_fts', 'sets_fts'):
        dst.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS {index} USING fts5("
                    f"name, tokenize='trigram', content='')")


def _ensure_quest_place_columns(dst):
    """Add the place columns to a model that predates them.

    A full build recreates `r_quests` from the DDL, but `--tables quests`
    against an older model copies that model and rewrites the group, so the two
    columns have to be added before the copy loop writes fifteen values into a
    thirteen-column table.
    """
    columns = {row[1] for row in dst.execute('PRAGMA table_info(r_quests)')}
    for name in ('start_where', 'end_where'):
        if name not in columns:
            dst.execute(f'ALTER TABLE r_quests ADD COLUMN {name} TEXT')


def _ensure_item_durability_column(dst):
    """Add `r_items.max_durability` to a model that predates it.

    A full build recreates `r_items` from the DDL, but `--tables items`
    against an older model copies that model and rewrites the group, so the
    column (and the view over it) has to exist before the copy loop writes
    twelve values into an eleven-column table.
    """
    columns = {row[1] for row in dst.execute('PRAGMA table_info(r_items)')}
    if columns and 'max_durability' not in columns:
        dst.execute('ALTER TABLE r_items ADD COLUMN max_durability INTEGER')
        dst.execute('DROP VIEW IF EXISTS v_items')
        dst.execute('CREATE VIEW v_items AS SELECT id,name,item_class,quality,'
                    'sell_price_copper,starts_quest,wowhead,source_db,'
                    'source_table,source_id,built_at,max_durability FROM r_items')


def _load_zones(dst, src, built):
    """The zone vocabulary: the map tables' area names, copied once per build.

    `r_quests.zone` holds a QuestSort, which is an area name for most quests and
    a category ("Legendary", "Warlock", "Seasonal") for 983 of 4,243 rows, so a
    renderer cannot tell a place from a category without the list. It is copied
    rather than joined because the site reads the read model and nothing else,
    and it is the only copy: a renderer asks this table, never a constant.
    """
    dst.execute('DROP TABLE IF EXISTS r_zones')
    dst.execute('CREATE TABLE r_zones(area_id INTEGER PRIMARY KEY, name TEXT NOT NULL, '
                'parent_area_id INTEGER, continent_id INTEGER, built_at TEXT)')
    tables = {row[0] for row in src.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    if 'db2_areas' not in tables:
        # A KB fixture built without the map tables has no vocabulary to copy.
        # The model still carries the table, empty, so every reader sees "this
        # build names no zones" instead of a missing-table crash: the quests
        # group is otherwise buildable from a five-table KB.
        dst.execute('CREATE INDEX ix_r_zones_name ON r_zones(name)')
        return 0
    rows = src.execute('select area_id, name, parent_area_id, continent_id from db2_areas '
                       'where name is not null and name <> "" order by cast(area_id as integer), '
                       'area_id').fetchall()
    dst.executemany('insert into r_zones values (?,?,?,?,?)',
                    [(int(row['area_id']), row['name'], _int_or_none(row['parent_area_id']),
                      _int_or_none(row['continent_id']), built) for row in rows
                     if _int_or_none(row['area_id']) is not None])
    dst.execute('CREATE INDEX ix_r_zones_name ON r_zones(name)')
    return dst.execute('select count(*) from r_zones').fetchone()[0]


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _has_search_tables(conn):
    """True when a model carries the spell and set rows and their indexes.

    The no-op check uses this: a model whose stamps agree but which has no
    `spells_fts` is stale in exactly the way this build exists to fix, so it
    must rebuild once rather than answer "nothing changed". `r_zones` is here
    for the same reason: a model built before the zone vocabulary existed
    cannot answer which quest values are places, so it is stale by shape.
    """
    names = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not {'r_spells', 'r_sets', 'spells_fts', 'sets_fts', 'r_zones'} <= names:
        return False
    # `r_items.max_durability` is here for the same reason: a model built
    # before the durability extract existed cannot answer a repair-cost
    # question, so it is stale by shape even when every stamp still agrees.
    if 'r_items' not in names:
        return False
    columns = {row[1] for row in conn.execute('PRAGMA table_info(r_items)')}
    return 'max_durability' in columns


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
    durability_sha = sha(DURABILITY_CSV) if DURABILITY_CSV.is_file() else ''
    # The pinned dataset is an input like any other: a re-pin that changes its
    # bytes or its version must rebuild, or the overlay would keep serving rows
    # whose provenance no longer matches the file they claim to come from.
    overlay = overlay_stamp()
    objectives_mtime = QUESTS_JSON.stat().st_mtime if QUESTS_JSON.is_file() else 0.0
    entities_mtime = (QUEST_ENTITIES.stat().st_mtime
                      if QUEST_ENTITIES.is_file() else 0.0)
    if OUT.exists() and not force and not partial:
        con = sqlite3.connect(f'file:{OUT}?mode=ro', uri=True)
        stored = dict(con.execute('SELECT key, value FROM read_model_meta').fetchall())
        complete = _has_search_tables(con)
        con.close()
        # Both gates are content, not clock: a re-copy resets mtime without
        # changing a byte, and a model stamped before the hashes existed carries
        # neither. A partial rebuild never no-ops — it has to write the groups
        # it was named, leaving the rest stamped with the evidence they were
        # built from. A full build whose stamps disagree rebuilds exactly once.
        hashed = (stored.get('source_sha256') == digest
                  and stored.get('quests_json_sha256') == objectives_sha
                  and stored.get('quest_entities_sha256') == entities_sha
                  and stored.get('quest_facts_sha256') == facts_sha
                  and stored.get('item_source_overlay_sha256', '')
                  == overlay['sha256']
                  and stored.get('item_source_overlay_version', '')
                  == overlay['version']
                  and stored.get('durability_sha256', '') == durability_sha)
        stamped = (stored.get('source_mtime')
                   and abs(float(stored['source_mtime']) - mtime) < 0.001
                   and stored.get('quests_json_mtime')
                   and abs(float(stored['quests_json_mtime']) - objectives_mtime) < 0.001
                   and stored.get('quest_entities_mtime')
                   and abs(float(stored['quest_entities_mtime']) - entities_mtime) < 0.001)
        if (hashed or stamped) and complete:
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
      wowhead TEXT,source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT,
      -- The KB's own turn-in and pickup places. `zone` holds the quest's
      -- QuestSort: an area name for most quests, a category ("Legendary",
      -- "Warlock", "Seasonal") for 983 of 4,243 rows. The place is here.
      start_where TEXT,end_where TEXT);
    -- The area names this build calls zones, copied from the map tables. A
    -- renderer asks this table before it labels a value a zone; nothing in the
    -- site holds a second list.
    CREATE TABLE r_zones(area_id INTEGER PRIMARY KEY,name TEXT NOT NULL,
      parent_area_id INTEGER,continent_id INTEGER,built_at TEXT);
    CREATE TABLE r_items(id INTEGER PRIMARY KEY,name TEXT,item_class TEXT,quality INTEGER,
      sell_price_copper INTEGER,starts_quest INTEGER,wowhead TEXT,
      source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT,
      -- Per-item max durability from the CMaNGOS extract beside the neighbour
      -- sources; NULL where the extract names no row for the id. Additive:
      -- the join never removes an r_items row.
      max_durability INTEGER);
    CREATE TABLE r_npcs(id INTEGER PRIMARY KEY,name TEXT,zone TEXT,faction TEXT,
      source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT);
    ''' + SPELLS_DDL + SETS_DDL + '''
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
    CREATE VIRTUAL TABLE spells_fts USING fts5(name, tokenize='trigram', content='');
    CREATE VIRTUAL TABLE sets_fts USING fts5(name, tokenize='trigram', content='');
    CREATE VIEW v_quests AS SELECT id,name,quest_level,required_level,faction,zone,
      start_npc,end_npc,wowhead,source_db,source_table,source_id,built_at,
      start_where,end_where FROM r_quests;
    CREATE VIEW v_items AS SELECT id,name,item_class,quality,sell_price_copper,
      starts_quest,wowhead,source_db,source_table,source_id,built_at,
      max_durability FROM r_items;
    CREATE VIEW v_npcs AS SELECT id,name,zone,faction,source_db,source_table,
      source_id,built_at FROM r_npcs;
    CREATE INDEX ix_r_quests_zone ON r_quests(zone);
    CREATE INDEX ix_r_items_class ON r_items(item_class);
    CREATE INDEX ix_r_npcs_zone ON r_npcs(zone);
    ''' + OVERLAY_DDL)
    else:
        for group in sorted(groups):
            clear_group(dst, group)
    _ensure_search_tables(dst)
    _ensure_quest_place_columns(dst)
    _ensure_item_durability_column(dst)
    zones = _load_zones(dst, src, built) if 'quests' in groups else None
    if 'quests' in groups:
      for row in src.execute('select * from quests'):
        dst.execute('insert into r_quests values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['quest_level'], row['required_level'],
                     row['faction'], row['zone'], row['start_npc'], row['end_npc'],
                     row['wowhead'], 'wow_forever.db', 'quests', row['id'], built,
                     row['start_where'], row['end_where']))
        dst.execute('insert into quests_fts(rowid,name) values (?,?)', (row['id'], row['name']))
    durability_meta = {}
    if 'items' in groups:
      durability, durability_meta = _load_durability()
      for row in src.execute('select * from items'):
        dst.execute('insert into r_items values (?,?,?,?,?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['item_class'], row['quality'],
                     row['sell_price_copper'], row['starts_quest'], row['wowhead'],
                     'wow_forever.db', 'items', row['id'], built,
                     durability.get(_int_or_none(row['id']))))
        dst.execute('insert into items_fts(rowid,name) values (?,?)', (row['id'], row['name']))
    if 'npcs' in groups:
      for row in src.execute('select * from npcs'):
        dst.execute('insert into r_npcs values (?,?,?,?,?,?,?,?)',
                    (row['id'], row['name'], row['zone'], row['faction'],
                     'wow_forever.db', 'npcs', row['id'], built))
        dst.execute('insert into npcs_fts(rowid,name) values (?,?)', (row['id'], row['name']))

    # Spells and sets are KB-only tables, so their names are mirrored into the
    # read model and indexed here rather than joined from another database at
    # query time. A nameless row is not a page and is not a hit: the page would
    # have no title. An id that is not a number has no route either.
    if 'spells' in groups:
      try:
        for row in src.execute(
              "select spell_id, name, subtext, category_name from db2_spells "
              "where name is not null and name <> '' "
              "order by cast(spell_id as integer), spell_id"):
            ident = _int_id(row['spell_id'])
            if ident is None:
                continue
            dst.execute('insert into r_spells values (?,?,?,?,?)',
                        (ident, row['name'], row['subtext'],
                         row['category_name'], built))
            dst.execute('insert into spells_fts(rowid,name) values (?,?)',
                        (ident, row['name']))
      except sqlite3.OperationalError:
        print('WOW_READ_SPELLS absent: no db2_spells table in the KB')
    if 'sets' in groups:
      try:
        skills = {str(row['skill_line_id']): row['name'] for row in
                  src.execute('select skill_line_id, name from db2_skill_lines')}
      except sqlite3.OperationalError:
        skills = {}
      try:
        for row in src.execute(
              "select set_id, name, required_skill, item_ids_json "
              "from db2_item_sets where name is not null and name <> '' "
              "order by cast(set_id as integer), set_id"):
            ident = _int_id(row['set_id'])
            if ident is None:
                continue
            skill = str(row['required_skill'] or '')
            profession = None if skill in ('', '0') else skills.get(skill)
            dst.execute('insert into r_sets values (?,?,?,?,?)',
                        (ident, row['name'], profession,
                         _piece_count(row['item_ids_json']), built))
            dst.execute('insert into sets_fts(rowid,name) values (?,?)',
                        (ident, row['name']))
      except sqlite3.OperationalError:
        print('WOW_READ_SETS absent: no db2_item_sets table in the KB')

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
    # The overlay is item data, so it belongs to the items group: a hotfix that
    # rebuilds items rebuilds it, and a quests-only rebuild leaves it alone.
    overlay_meta = (_load_item_source_overlay(dst, src, built, overlay)
                    if 'items' in groups else {})

    counts = {
        'quests': dst.execute('select count(*) from r_quests').fetchone()[0],
        'items': dst.execute('select count(*) from r_items').fetchone()[0],
        'npcs': dst.execute('select count(*) from r_npcs').fetchone()[0],
        'objectives': dst.execute('select count(*) from r_quest_objectives').fetchone()[0],
        'rewards': dst.execute('select count(*) from r_quest_rewards').fetchone()[0],
        'spells': dst.execute('select count(*) from r_spells').fetchone()[0],
        'sets': dst.execute('select count(*) from r_sets').fetchone()[0],
        'zones': zones or 0,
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
    if 'items' in groups:
        pairs += [
        ('item_source_overlay', overlay_meta['item_source_overlay']),
        ('item_source_overlay_sha256', overlay_meta['item_source_overlay_sha256']),
        ('item_source_overlay_version', overlay_meta['item_source_overlay_version']),
        ('item_source_overlay_release', overlay_meta['item_source_overlay_release']),
        ('item_source_overlay_commit', overlay_meta['item_source_overlay_commit']),
        ('item_source_overlay_rows', overlay_meta['item_source_overlay_rows']),
        ('item_source_overlay_items', overlay_meta['item_source_overlay_items']),
        ('item_source_overlay_scope', overlay_meta['item_source_overlay_scope']),
        ('item_source_overlay_absent', overlay_meta['item_source_overlay_absent']),
        ('durability_extract', durability_meta['durability_extract']),
        ('durability_sha256', durability_meta['durability_sha256']),
        ('durability_rows', durability_meta['durability_rows']),
        ('durability_absent', durability_meta['durability_absent']),
        ('durability_licence', durability_meta['durability_licence']),
        ('durability_upstream', durability_meta['durability_upstream']),
        ]
    for key, value in pairs:
        dst.execute('insert or replace into read_model_meta values (?,?)', (key, value))
    dst.commit()
    src.close(); dst.close()
    os.replace(TMP, OUT)
    print(f'WOW_READ_BUILD OK built_at={built} counts={counts} '
          f'quests_by_source={by_source}')
    if 'items' in groups:
        absent = overlay_meta['item_source_overlay_absent']
        if absent:
            print(f'WOW_READ_OVERLAY absent: {absent}')
        else:
            print(f"WOW_READ_OVERLAY rows={overlay_meta['item_source_overlay_rows']} "
                  f"items={overlay_meta['item_source_overlay_items']} "
                  f"scope={overlay_meta['item_source_overlay_scope']} "
                  f"dataset={OVERLAY_DATASET} "
                  f"version={overlay_meta['item_source_overlay_version']} "
                  f"release={overlay_meta['item_source_overlay_release']} "
                  f"sha256={overlay_meta['item_source_overlay_sha256']}")
        if durability_meta.get('durability_absent'):
            print(f"WOW_READ_DURABILITY absent: "
                  f"{durability_meta['durability_absent']}")
        else:
            print(f"WOW_READ_DURABILITY rows={durability_meta['durability_rows']} "
                  f"licence={durability_meta['durability_licence']} "
                  f"sha256={durability_meta['durability_sha256']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
