"""characters.db: schema ownership and snapshot writes.

The store takes a parsed dump block and writes typed rows under one snapshot.
Nothing here interprets reference data — item names, spell icons, node text and
activity rows live in the ref_* tables and are joined at read time.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .dumpio import LAB, as_list, num, parse_dump, text, wsync

SCHEMA = Path(__file__).with_name("schema.sql")
RETENTION = 3  # snapshots kept per character, per Ian's call


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def apply_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', '1')")
    conn.commit()


# ------------------------------------------------------------------ reference

REF_TABLES = {"items": "ref_items", "spells": "ref_spells", "talents": "ref_talents",
              "legacy": "ref_legacy_nodes", "activities": "ref_activities"}


def write_reference(conn: sqlite3.Connection, tables: dict) -> dict:
    counts = {}
    for name, rows in tables.items():
        table = REF_TABLES[name]
        conn.execute(f"DELETE FROM {table}")
        payload = list(rows.values())
        if not payload:
            counts[name] = 0
            continue
        cols = list(payload[0].keys())
        placeholders = ",".join("?" * len(cols))
        conn.executemany(
            f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({placeholders})",
            [tuple(row.get(c) for c in cols) for row in payload],
        )
        counts[name] = len(payload)
    conn.commit()
    return counts


def write_quest_reference(conn: sqlite3.Connection, quest_db: dict) -> int:
    conn.execute("DELETE FROM ref_quests")
    rows = []
    for key, quest in quest_db.items():
        if not isinstance(quest, dict):
            continue
        sources = quest.get("source")
        rows.append((
            int(key),
            text(quest.get("title")),
            num(quest.get("level")),
            text(quest.get("zone")),
            text(quest.get("objectiveText")),
            num(quest.get("xp")),
            ",".join(sources) if isinstance(sources, list) else None,
        ))
    conn.executemany(
        "INSERT OR REPLACE INTO ref_quests (quest_id, title, level, zone, objective_text, xp, sources)"
        " VALUES (?,?,?,?,?,?,?)", rows)
    conn.commit()
    return len(rows)


# ------------------------------------------------------------------ characters

def _ident(conn, slug, realm, name, surname, seen, given=None, cls=None, race=None) -> int:
    """Resolve a character row, adopting a one-token name from an older dump.

    Dumps from addon < 0.21.4 carry the given name only, so the same character
    arrives first as `Elan` and later as `Elan Sleazebagano`. Matching on realm
    plus given name (and class/race when known) keeps one row and one history
    instead of splitting the character in two.
    """
    given = given or (name.split(" ", 1)[0] if name else slug)
    row = conn.execute("SELECT id, realm FROM characters WHERE slug = ?", (slug,)).fetchone()
    if row is not None and row["realm"] != realm:
        # Same given name on another realm: suffix the slug rather than merging
        # two characters into one row.
        slug = f"{slug}-{realm}"
        row = conn.execute("SELECT id, realm FROM characters WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT id FROM characters WHERE realm = ? AND given = ?"
            " AND (class IS NULL OR ? IS NULL OR class = ?)"
            " AND (race  IS NULL OR ? IS NULL OR race  = ?)",
            (realm, given, cls, cls, race, race)).fetchone()
        if row is not None:
            conn.execute(
                "UPDATE characters SET slug = ?, name = ?, surname = ?, class = COALESCE(?, class),"
                " race = COALESCE(?, race), last_seen = ? WHERE id = ?",
                (slug, name, surname, cls, race, seen, row["id"]))
            return int(row["id"])
    if row is not None:
        conn.execute("UPDATE characters SET name = ?, surname = ?, given = ?, last_seen = ? WHERE id = ?",
                     (name, surname, given, seen, row["id"]))
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO characters (slug, realm, name, given, surname, class, race, first_seen, last_seen)"
        " VALUES (?,?,?,?,?,?,?,?,?)", (slug, realm, name, given, surname, cls, race, seen, seen))
    return int(cur.lastrowid)


def _new_snapshot(conn, character_id, *, source, sha, name, addon_version, build,
                  export_schema, captured_at, complete=1) -> int:
    cur = conn.execute(
        "INSERT INTO snapshots (character_id, source, source_sha256, source_name, addon_version,"
        " client_build, export_schema, captured_at, imported_at, complete)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (character_id, source, sha, name, addon_version, build, export_schema,
         captured_at, now(), complete))
    return int(cur.lastrowid)


def _iso(epoch):
    if not isinstance(epoch, int) or epoch <= 0:
        return None
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_block(conn: sqlite3.Connection, key: str, block: dict, **kwargs) -> int:
    """Write one snapshot, rolling the whole character back if any row fails.

    A dump that trips a constraint halfway through must leave nothing behind:
    a half-imported snapshot would read as real state and every export would
    inherit the lie.
    """
    try:
        return _write_block(conn, key, block, **kwargs)
    except Exception:
        conn.rollback()
        raise


def _write_block(conn: sqlite3.Connection, key: str, block: dict, *, source_name: str,
                 sha: str, slug: str, full_name: str) -> int:
    """One dump block -> one snapshot plus its typed rows."""
    ch = block.get("character") or {}
    build = text(ch.get("clientBuild"))
    realm = text(ch.get("realmId")) or (key.rsplit("-", 1)[-1] if "-" in key else "unknown")
    given = text(ch.get("name")) or key.rsplit("-", 1)[0]
    surname = full_name[len(given):].strip() if full_name.startswith(given + " ") else None
    captured = _iso(num(block.get("dumpedAt")) or num((block.get("guild") or {}).get("capturedAt")))

    char_id = _ident(conn, slug, realm, full_name, surname, captured or now(),
                     given=given, cls=text(ch.get("classToken")) or text(ch.get("class")),
                     race=text(ch.get("raceToken")) or text(ch.get("race")))
    snap = _new_snapshot(conn, char_id, source="hermesaddon", sha=sha, name=source_name,
                         addon_version=text(ch.get("addonVersion")), build=build,
                         export_schema=num(block.get("schema")), captured_at=captured)

    guild = block.get("guild") or {}
    played = block.get("played") or {}
    pvp = block.get("pvp") or {}
    conn.execute(
        "INSERT INTO identity (snapshot_id, level, class, race, faction, zone, sub_zone, map_id,"
        " pos_x, pos_y, bind_location, money_copper, xp, xp_max, rested_xp, max_quests,"
        " quest_green_range, played_total_s, played_level_s, honor, honor_max, honor_level,"
        " guild_name, guild_rank, guild_rank_index, guild_total, guild_online, resting)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (snap, num(ch.get("level")), text(ch.get("class")), text(ch.get("race")),
         text(ch.get("faction")), text(ch.get("zone")), text(ch.get("subZone")),
         num(ch.get("mapID")), num(ch.get("x")), num(ch.get("y")), text(ch.get("bindLocation")),
         num(ch.get("moneyCopper")), num(ch.get("xp")), num(ch.get("xpMax")),
         num(ch.get("restedXp")), num(ch.get("maxQuests")), num(ch.get("questGreenRange")),
         num(played.get("totalSeconds")), num(played.get("levelSeconds")),
         num(pvp.get("honor")), num(pvp.get("honorMax")), num(pvp.get("honorLevel")),
         text(guild.get("name")) if guild.get("inGuild") else None,
         text(guild.get("rank")) if guild.get("inGuild") else None,
         num(guild.get("rankIndex")) if guild.get("inGuild") else None,
         num(guild.get("total")) if guild.get("inGuild") else None,
         num(guild.get("online")) if guild.get("inGuild") else None,
         1 if ch.get("resting") else 0))

    stats = block.get("stats") or {}
    conn.executemany("INSERT OR REPLACE INTO stats (snapshot_id, name, value) VALUES (?,?,?)",
                     [(snap, k, v) for k, v in stats.items()
                      if isinstance(v, (int, float)) and not isinstance(v, bool)])

    ids, _ignored = wsync.quest_ids_from_block(block)
    conn.executemany("INSERT OR REPLACE INTO quests_completed (snapshot_id, quest_id) VALUES (?,?)",
                     [(snap, q) for q in ids])

    for quest in as_list(block.get("quests") or {}):
        if not isinstance(quest, dict):
            continue
        qid = num(quest.get("id"))
        if qid is None:
            continue
        rewards = quest.get("rewards") or {}
        conn.execute("INSERT OR REPLACE INTO quests_open (snapshot_id, quest_id, title, level, zone,"
                     " complete, money, xp) VALUES (?,?,?,?,?,?,?,?)",
                     (snap, int(qid), text(quest.get("title")), num(quest.get("level")),
                      text(quest.get("zone")), 1 if quest.get("complete") else 0,
                      num(rewards.get("money")), num(rewards.get("xp"))))
        objectives = as_list(quest.get("objectives") or {})
        for idx, obj in enumerate(objectives):
            if not isinstance(obj, dict):
                continue
            conn.execute("INSERT OR REPLACE INTO quest_objectives (snapshot_id, quest_id, idx, text,"
                         " have, need, done) VALUES (?,?,?,?,?,?,?)",
                         (snap, int(qid), idx, text(obj.get("text")), num(obj.get("have")),
                          num(obj.get("need")), 1 if obj.get("done") else 0))

    for item in as_list(block.get("equipment") or {}):
        if not isinstance(item, dict) or num(item.get("id")) is None or text(item.get("slot")) is None:
            continue
        # The tooltip is a rendered view, but it is the only place the client
        # exposes transmog and appearance state. Lift those two facts out and
        # drop the text: it changes with spell power and can never be reference.
        tip = item.get("tooltip") if isinstance(item.get("tooltip"), list) else []
        transmog, appearance = None, None
        for idx, line in enumerate(tip):
            if not isinstance(line, str):
                continue
            if line.strip() == "Transmogrified to:" and idx + 1 < len(tip):
                transmog = text(tip[idx + 1])
            if "haven't collected this appearance" in line:
                appearance = 0
        if appearance is None and tip:
            appearance = 1
        conn.execute("INSERT OR REPLACE INTO equipment (snapshot_id, slot, item_id, durability,"
                     " durability_max, transmog, appearance) VALUES (?,?,?,?,?,?,?)",
                     (snap, text(item.get("slot")), int(num(item["id"])),
                      num(item.get("durability")), num(item.get("durabilityMax")),
                      transmog, appearance))

    for bag in as_list(block.get("bags") or {}):
        if not isinstance(bag, dict):
            continue
        bag_index = num(bag.get("index"))
        for item in as_list(bag.get("items") or {}):
            if not isinstance(item, dict) or num(item.get("id")) is None or num(item.get("slot")) is None:
                continue
            count = num(item.get("count"))
            conn.execute("INSERT OR REPLACE INTO bag_items (snapshot_id, bag_index, slot, item_id,"
                         " count) VALUES (?,?,?,?,?)",
                         (snap, int(num(bag_index) or 0), int(num(item.get("slot"))),
                          int(num(item["id"])), 1 if count is None else int(count)))

    for rep in as_list(block.get("reputation") or {}):
        if not isinstance(rep, dict) or not text(rep.get("name")):
            continue
        conn.execute("INSERT OR REPLACE INTO reputations (snapshot_id, faction, standing, value,"
                     " floor, ceiling) VALUES (?,?,?,?,?,?)",
                     (snap, text(rep["name"]), text(rep.get("standing")), num(rep.get("value")),
                      num(rep.get("floor")), num(rep.get("ceiling"))))

    for prof in as_list(block.get("professions") or {}):
        if not isinstance(prof, dict) or num(prof.get("skillID")) is None:
            continue
        conn.execute("INSERT OR REPLACE INTO professions (snapshot_id, skill_id, name, rank,"
                     " max_rank, kind) VALUES (?,?,?,?,?,?)",
                     (snap, int(num(prof["skillID"])), text(prof.get("name")),
                      num(prof.get("rank")), num(prof.get("maxRank")), text(prof.get("group"))))

    talents = block.get("talents") or {}
    for node in as_list(talents.get("nodes") or {}):
        if not isinstance(node, dict) or num(node.get("spellID")) is None:
            continue
        conn.execute("INSERT OR REPLACE INTO talents (snapshot_id, spell_id, tree, rank, max_rank)"
                     " VALUES (?,?,?,?,?)",
                     (snap, int(num(node["spellID"])), text(node.get("tree")),
                      num(node.get("rank")), num(node.get("maxRank"))))
    for tree in as_list(talents.get("trees") or {}):
        if isinstance(tree, dict) and text(tree.get("name")):
            conn.execute("INSERT OR REPLACE INTO talent_trees (snapshot_id, tree, points)"
                         " VALUES (?,?,?)", (snap, text(tree["name"]), num(tree.get("points")) or 0))
    conn.execute("INSERT OR REPLACE INTO talent_totals (snapshot_id, spent, unspent) VALUES (?,?,?)",
                 (snap, num(talents.get("spent")), num(talents.get("unspent"))))

    for button in as_list(block.get("actionBars") or {}):
        if not isinstance(button, dict):
            continue
        bar = int(num(button.get("bar")) or 0)
        slot = int(num(button.get("slot")) or 0)
        if slot == 0:
            continue
        conn.execute("INSERT OR REPLACE INTO action_bars (snapshot_id, bar, slot, kind, entry_id,"
                     " name, bound_key) VALUES (?,?,?,?,?,?,?)",
                     (snap, bar, slot, text(button.get("kind")), num(button.get("id")),
                      text(button.get("name")), text(button.get("key"))))

    for aura in as_list(block.get("auras") or {}):
        if not isinstance(aura, dict) or num(aura.get("id")) is None:
            continue
        conn.execute("INSERT OR REPLACE INTO auras (snapshot_id, aura_id, name, stacks, expires_at)"
                     " VALUES (?,?,?,?,?)",
                     (snap, int(num(aura["id"])), text(aura.get("name")) or "",
                      num(aura.get("stacks")), num(aura.get("expiresAt"))))

    for cur in as_list(block.get("currencies") or {}):
        if not isinstance(cur, dict) or num(cur.get("id")) is None:
            continue
        conn.execute("INSERT OR REPLACE INTO currencies (snapshot_id, currency_id, name, quantity)"
                     " VALUES (?,?,?,?)",
                     (snap, int(num(cur["id"])), text(cur.get("name")) or "",
                      num(cur.get("quantity"))))

    for cd in as_list(block.get("cooldowns") or {}):
        if not isinstance(cd, dict) or num(cd.get("id")) is None:
            continue
        conn.execute("INSERT OR REPLACE INTO cooldowns (snapshot_id, kind, entry_id, name, ready_at,"
                     " remaining_s) VALUES (?,?,?,?,?,?)",
                     (snap, text(cd.get("kind")) or "item", int(num(cd["id"])),
                      text(cd.get("name")) or "", num(cd.get("readyAt")),
                      num(cd.get("remainingSeconds"))))

    if guild.get("inGuild"):
        for member in as_list(guild.get("members") or {}):
            if not isinstance(member, dict) or not text(member.get("name")):
                continue
            conn.execute("INSERT OR REPLACE INTO guild_members (snapshot_id, name, class, level,"
                         " rank, rank_index, zone, online) VALUES (?,?,?,?,?,?,?,?)",
                         (snap, text(member["name"]), text(member.get("class")),
                          num(member.get("level")), text(member.get("rank")),
                          num(member.get("rankIndex")), text(member.get("zone")),
                          1 if member.get("online") else 0))

    for event in as_list((block.get("eventLog") or {}).get("entries") or {}):
        if not isinstance(event, dict) or num(event.get("at")) is None:
            continue
        payload = {k: v for k, v in event.items() if k not in ("at", "kind")}
        conn.execute("INSERT INTO events (snapshot_id, at_epoch, kind, payload) VALUES (?,?,?,?)",
                     (snap, int(num(event["at"])), text(event.get("kind")) or "unknown",
                      json.dumps(payload, sort_keys=True)))

    conn.commit()
    return snap


def prune(conn: sqlite3.Connection, keep: int = RETENTION) -> int:
    """Keep the newest `keep` complete snapshots per character."""
    removed = 0
    for row in conn.execute("SELECT id FROM characters").fetchall():
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM snapshots WHERE character_id = ? AND complete = 1 ORDER BY id DESC",
            (row["id"],)).fetchall()]
        for old in ids[keep:]:
            conn.execute("DELETE FROM snapshots WHERE id = ?", (old,))
            removed += 1
    conn.commit()
    return removed


def import_dump(conn: sqlite3.Connection, path: Path, slug_of) -> list[dict]:
    """Import every character in one dump file."""
    db, chars = parse_dump(path)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    results = []
    for key, block in chars.items():
        if not isinstance(block, dict):
            results.append({"character": key, "slug": None, "snapshot": None,
                            "skipped": "block is not a table"})
            continue
        full_name = wsync.full_name_for(key, block)
        slug = slug_of(key, block, full_name)
        snap = write_block(conn, key, block, source_name=path.name, sha=sha,
                           slug=slug, full_name=full_name)
        results.append({"character": key, "slug": slug, "snapshot": snap})
    return results


# ------------------------------------------------------------------ lean export

def import_export(conn: sqlite3.Connection, db: dict, *, source_name: str, sha: str,
                  slug_of) -> list[dict]:
    """Import the addon's lean export (schema 3) instead of the full dump.

    Same rows, same tables: the export carries state, the reference tables carry
    the rest. This is the path that lets the full dump be retired.
    """
    export = db.get("export") or {}
    # 0.22.0 writes the entries flat under `export`; accept a nested
    # `export.characters` too so either shape imports.
    entries = export.get("characters")
    if not isinstance(entries, dict) or not entries:
        entries = {k: v for k, v in export.items()
                   if k not in ("schema", "addonVersion", "characters")
                   and isinstance(v, dict) and "character" in v}
    results = []
    for key, lean in entries.items():
        if not isinstance(lean, dict):
            continue
        ch = lean.get("character") or {}
        name = text(ch.get("nameFull")) or text(ch.get("name")) or key
        slug = slug_of(key, lean, name)
        realm = key.rsplit("-", 1)[-1] if "-" in key else "unknown"
        surname = name.split(" ", 1)[1] if " " in name else None
        captured = _iso(num(lean.get("capturedAt")))
        char_id = _ident(conn, slug, realm, name, surname, captured or now(),
                         given=text(ch.get("name")) or name.split(" ")[0],
                         cls=text(ch.get("classToken")) or text(ch.get("class")),
                         race=text(ch.get("raceToken")) or text(ch.get("race")))
        snap = _new_snapshot(conn, char_id, source="hermesaddon-export", sha=sha,
                             name=source_name, addon_version=text(lean.get("addonVersion")),
                             build=text(lean.get("clientBuild")),
                             export_schema=num(lean.get("schema")), captured_at=captured)
        try:
            conn.execute(
                "INSERT INTO identity (snapshot_id, level, class, race, faction, zone, sub_zone,"
                " map_id, pos_x, pos_y, bind_location, money_copper, xp, xp_max, rested_xp,"
                " max_quests, guild_name, guild_rank, guild_rank_index, guild_total, guild_online)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (snap, num(ch.get("level")), text(ch.get("class")), text(ch.get("race")),
                 text(ch.get("faction")), text(ch.get("zone")), text(ch.get("subZone")),
                 num(ch.get("mapID")), num(ch.get("x")), num(ch.get("y")),
                 text(ch.get("bindLocation")), num(ch.get("moneyCopper")), num(ch.get("xp")),
                 num(ch.get("xpMax")), num(ch.get("restedXp")), num(ch.get("maxQuests")),
                 (lean.get("guild") or {}).get("name"), (lean.get("guild") or {}).get("rank"),
                 (lean.get("guild") or {}).get("rankIndex"),
                 (lean.get("guild") or {}).get("total"),
                 (lean.get("guild") or {}).get("online")))
            stats = lean.get("stats") or {}
            conn.executemany("INSERT OR REPLACE INTO stats (snapshot_id, name, value) VALUES (?,?,?)",
                             [(snap, k, v) for k, v in stats.items()
                              if isinstance(v, (int, float)) and not isinstance(v, bool)])
            from . import codec
            conn.executemany(
                "INSERT OR REPLACE INTO quests_completed (snapshot_id, quest_id) VALUES (?,?)",
                [(snap, q) for q in codec.decode(lean.get("questsCompleted") or "")])
            for quest in lean.get("questsOpen") or []:
                qid = num(quest.get("id"))
                if qid is None:
                    continue
                conn.execute("INSERT OR REPLACE INTO quests_open (snapshot_id, quest_id, complete)"
                             " VALUES (?,?,?)", (snap, int(qid), 1 if quest.get("complete") else 0))
                for idx, obj in enumerate(quest.get("objectives") or []):
                    conn.execute("INSERT OR REPLACE INTO quest_objectives (snapshot_id, quest_id, idx,"
                                 " have, need, done) VALUES (?,?,?,?,?,?)",
                                 (snap, int(qid), idx, num(obj.get("have")), num(obj.get("need")),
                                  1 if obj.get("done") else 0))
            for item in lean.get("equipment") or []:
                if num(item.get("id")) is None or text(item.get("slot")) is None:
                    continue
                conn.execute("INSERT OR REPLACE INTO equipment (snapshot_id, slot, item_id, durability,"
                             " durability_max, transmog) VALUES (?,?,?,?,?,?)",
                             (snap, text(item["slot"]), int(num(item["id"])),
                              num(item.get("durability")), num(item.get("maxDurability")),
                              text(item.get("transmog"))))
            for bag in lean.get("bags") or []:
                for item in bag.get("items") or []:
                    if num(item.get("id")) is None or num(item.get("slot")) is None:
                        continue
                    count = num(item.get("count"))
                    conn.execute("INSERT OR REPLACE INTO bag_items (snapshot_id, bag_index, slot,"
                                 " item_id, count) VALUES (?,?,?,?,?)",
                                 (snap, int(num(bag.get("index")) or 0), int(num(item["slot"])),
                                  int(num(item["id"])), 1 if count is None else int(count)))
            talents = lean.get("talents") or {}
            for node in talents.get("nodes") or []:
                if num(node.get("spell")) is None:
                    continue
                conn.execute("INSERT OR REPLACE INTO talents (snapshot_id, spell_id, rank)"
                             " VALUES (?,?,?)", (snap, int(num(node["spell"])), num(node.get("rank"))))
            for tree in talents.get("trees") or []:
                if text(tree.get("name")):
                    conn.execute("INSERT OR REPLACE INTO talent_trees (snapshot_id, tree, points)"
                                 " VALUES (?,?,?)", (snap, text(tree["name"]), num(tree.get("points")) or 0))
            conn.execute("INSERT OR REPLACE INTO talent_totals (snapshot_id, spent, unspent)"
                         " VALUES (?,?,?)", (snap, num(talents.get("spent")), num(talents.get("unspent"))))
            for rep in lean.get("reputation") or []:
                if text(rep.get("name")):
                    conn.execute("INSERT OR REPLACE INTO reputations (snapshot_id, faction, standing,"
                                 " value) VALUES (?,?,?,?)",
                                 (snap, text(rep["name"]), text(rep.get("standing")), num(rep.get("value"))))
            for prof in lean.get("professions") or []:
                if num(prof.get("id")) is None:
                    continue
                conn.execute("INSERT OR REPLACE INTO professions (snapshot_id, skill_id, rank, max_rank)"
                             " VALUES (?,?,?,?)", (snap, int(num(prof["id"])), num(prof.get("rank")),
                                                   num(prof.get("maxRank"))))
            guild = lean.get("guild") or {}
            for member in guild.get("members") or []:
                if not text(member.get("name")):
                    continue
                conn.execute("INSERT OR REPLACE INTO guild_members (snapshot_id, name, class, level,"
                             " rank_index, online) VALUES (?,?,?,?,?,?)",
                             (snap, text(member["name"]), text(member.get("class")),
                              num(member.get("level")), num(member.get("rank")),
                              1 if member.get("online") else 0))
            for event in lean.get("eventLog") or []:
                if num(event.get("at")) is None:
                    continue
                conn.execute("INSERT INTO events (snapshot_id, at_epoch, kind, payload) VALUES (?,?,?,?)",
                             (snap, int(num(event["at"])), text(event.get("kind")) or "unknown",
                              json.dumps({k: v for k, v in event.items() if k not in ("at", "kind")},
                                         sort_keys=True)))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        results.append({"character": key, "slug": slug, "snapshot": snap})
    return results
