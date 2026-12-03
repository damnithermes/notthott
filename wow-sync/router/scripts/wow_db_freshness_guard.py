#!/usr/bin/env python3
"""Freshness watchdog for the live WoW Forever databases.

Silent on unchanged status. Prints only on transition to WARN/STALE or recovery.
TSM source age is advisory; TSM never gates current-price reporting.
"""
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Repo root: WOW_FOREVER_HOME wins, else this file's tree (scripts -> router ->
# wow-sync -> repo).
REPO_ROOT = Path(os.environ.get("WOW_FOREVER_HOME")
                 or Path(__file__).resolve().parents[3])
sys.path.insert(0, str(REPO_ROOT / "wow-sync/databases/recipes/wow-forever-db"))
import db_paths  # noqa: E402

STATE = Path(os.environ.get(
    'WOW_FRESHNESS_STATE',
    str(Path.home() / '.hermes/cache/wow-db-freshness-state.json')))
AH_WARN = 1500   # 25m, not decision-grade
AH_STALE = 1800  # 30m
KB_WARN = 21600  # 6h
KB_STALE = 27000 # 7h30m
TSM_WARN = 21600  # 6h
TSM_STALE = 43200 # 12h
SOURCE_WARN = 86400  # AppData older than a day is context-only
VERIFIED_WARN = 3 * 86400
VERIFIED_STALE = 7 * 86400
READ_STALE = 300  # derived read model must be within 5m of KB refresh


def parse_stamp(value):
    if not value:
        return None
    for fmt in ('%Y%m%dT%H%M%SZ', '%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M:%SZ'):
        try:
            dt = datetime.strptime(str(value).replace('Z', ''), fmt.replace('Z', ''))
            return dt.replace(tzinfo=dt.tzinfo or timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def status_for(age, warn, stale):
    if age is None:
        return 'STALE'
    if age >= stale:
        return 'STALE'
    if age >= warn:
        return 'WARN'
    return 'OK'


def read_meta(path):
    con = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=10)
    meta = dict(con.execute('SELECT key,value FROM meta').fetchall())
    con.close()
    return meta


def checks(now):
    out = []
    ah = db_paths.AH_DB
    meta = read_meta(ah)
    stamp = parse_stamp(meta.get('retrieved_at'))
    age = None if stamp is None else int(now - stamp)
    out.append(('ah_cache', status_for(age, AH_WARN, AH_STALE), age,
                f"Blizzard house 111 retrieved_at={meta.get('retrieved_at')}"))

    kb = db_paths.KB_DB
    age = int(now - kb.stat().st_mtime)
    con = sqlite3.connect(f'file:{kb}?mode=ro', uri=True, timeout=10)
    quick = con.execute('PRAGMA quick_check').fetchone()[0]
    items = con.execute('SELECT count(*) FROM items').fetchone()[0]
    quests = con.execute('SELECT count(*) FROM quests').fetchone()[0]
    con.close()
    st = status_for(age, KB_WARN, KB_STALE)
    if quick != 'ok' or items < 30000 or quests < 4000:
        st = 'STALE'
    out.append(('wow_forever', st, age,
                f"quick_check={quick} items={items} quests={quests}"))

    tsm = db_paths.TSM_DB
    con = sqlite3.connect(f'file:{tsm}?mode=ro', uri=True, timeout=10)
    row = con.execute('SELECT started_at,rows FROM import_runs ORDER BY id DESC LIMIT 1').fetchone()
    con.close()
    stamp = parse_stamp(row[0]) if row else None
    age = None if stamp is None else int(now - stamp)
    out.append(('tsm', status_for(age, TSM_WARN, TSM_STALE), age,
                f"last_import={row[0] if row else 'none'} rows={row[1] if row else 0}"))

    read_db = db_paths.READ_DB
    if read_db.exists():
        con = sqlite3.connect(f'file:{read_db}?mode=ro', uri=True, timeout=10)
        rmeta = dict(con.execute('SELECT key,value FROM read_model_meta').fetchall())
        con.close()
        rbuilt = parse_stamp(rmeta.get('built_at'))
        rage = None if rbuilt is None else int(now - rbuilt)
        rstatus = status_for(rage, 300, READ_STALE)
        try:
            if abs(float(rmeta.get('source_mtime', 0)) - kb.stat().st_mtime) > 0.001:
                rstatus = 'STALE'
        except (TypeError, ValueError):
            rstatus = 'STALE'
        out.append(('wow_read', rstatus, rage,
                    f"built_at={rmeta.get('built_at')} source_mtime={rmeta.get('source_mtime')}"))

    verified = db_paths.VERIFIED_DB
    con = sqlite3.connect(f'file:{verified}?mode=ro', uri=True, timeout=10)
    row = con.execute('SELECT count(*), max(retrieved_at) FROM recipes').fetchone()
    con.close()
    vstamp = parse_stamp(row[1]) if row else None
    vage = None if vstamp is None else int(now - vstamp)
    vstatus = status_for(vage, VERIFIED_WARN, VERIFIED_STALE)
    if not row or row[0] == 0:
        vstatus = 'STALE'
    out.append(('verified_recipes', vstatus, vage,
                f"verified recipes={row[0] if row else 0} newest_evidence={row[1] if row else 'none'}"))

    app = db_paths.TSM_APPDATA
    if app.is_file():
        age = int(now - app.stat().st_mtime)
        state = 'WARN' if age >= SOURCE_WARN else 'OK'
        out.append(('tsm_appdata_source', state, age,
                    f"AppData mtime is advisory; refresh with wow_tsm_refresh.sh"))
    return out


def main():
    now = time.time()
    current = checks(now)
    prior = {}
    if STATE.exists():
        try:
            prior = json.loads(STATE.read_text())
        except (ValueError, OSError):
            prior = {}
    lines = []
    next_state = {}
    for name, status, age, detail in current:
        next_state[name] = status
        old = prior.get(name)
        if status != old:
            if status == 'OK':
                lines.append(f'RECOVERED {name}: fresh ({age}s) {detail}')
            else:
                lines.append(f'{status} {name}: age={age}s {detail}')
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(next_state, indent=1, sort_keys=True) + '\n', newline="")
    if lines:
        print('\n'.join(lines))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
