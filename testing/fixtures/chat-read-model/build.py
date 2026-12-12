#!/usr/bin/env python3
"""Build the chat read-model fixture: a small wow_read.db + wow_forever.db shape.

The live databases are gitignored, so CI gets this committed fixture instead.
It mirrors the tables the server reads, including the contentless FTS5 tables
(content='') whose names only exist in r_items / r_quests / r_npcs. Rows are
synthetic but shaped like production rows; item 868 is the golden page.

Rebuild with: python3 testing/fixtures/chat-read-model/build.py
Then regenerate the golden with: python3 testing/site_gates.py --write-golden
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "read.db"
BUILT_AT = "2026-12-02T04:53:37Z"

DDL = """
CREATE TABLE r_items(id INTEGER PRIMARY KEY,name TEXT,item_class TEXT,quality INTEGER,
      sell_price_copper INTEGER,starts_quest INTEGER,wowhead TEXT,
      source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT);
CREATE TABLE r_npcs(id INTEGER PRIMARY KEY,name TEXT,zone TEXT,faction TEXT,
      source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT);
CREATE TABLE r_quests(id INTEGER PRIMARY KEY,name TEXT,quest_level INTEGER,
      required_level INTEGER,faction TEXT,zone TEXT,start_npc TEXT,end_npc TEXT,
      wowhead TEXT,source_db TEXT,source_table TEXT,source_id INTEGER,built_at TEXT,
      start_where TEXT,end_where TEXT);
-- The map tables' area names, as the live builder copies them: the list a
-- renderer asks before it calls a value a zone. `zone` on a quest is a
-- QuestSort (an area name for most, a category for 983 live rows), so the two
-- are not the same question.
CREATE TABLE r_zones(area_id INTEGER PRIMARY KEY,name TEXT NOT NULL,
      parent_area_id INTEGER,continent_id INTEGER,built_at TEXT);
CREATE TABLE r_spells(id INTEGER PRIMARY KEY, name TEXT, subtext TEXT,
      category_name TEXT, built_at TEXT);
CREATE TABLE r_sets(id INTEGER PRIMARY KEY, name TEXT, profession TEXT,
      pieces INTEGER, built_at TEXT);
CREATE TABLE r_quest_objectives(quest_id INTEGER NOT NULL,ordinal INTEGER NOT NULL,
      kind TEXT,target_id INTEGER,target_name TEXT,count INTEGER,text TEXT,built_at TEXT,
      PRIMARY KEY(quest_id,ordinal));
CREATE TABLE r_quest_rewards(quest_id INTEGER NOT NULL,item_id INTEGER NOT NULL,
      name TEXT,effect TEXT,built_at TEXT,PRIMARY KEY(quest_id,item_id));
CREATE TABLE r_quest_detail(quest_id INTEGER PRIMARY KEY,xp INTEGER,repeatable INTEGER,
      objective_text TEXT,required_items TEXT,reputation TEXT,pre TEXT,next TEXT,
      source TEXT,built_at TEXT,
      description TEXT,completion_text TEXT,flags INTEGER,provided_items TEXT,
      client_build TEXT,stale TEXT,facts_source TEXT);
CREATE TABLE read_model_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE item_source_overlay(
      item_id INTEGER NOT NULL, kind TEXT NOT NULL, source_kind TEXT NOT NULL,
      source_id INTEGER NOT NULL, name TEXT, zone TEXT, min_level INTEGER,
      max_level INTEGER, extra TEXT, chance REAL,
      dataset TEXT NOT NULL, dataset_version TEXT NOT NULL,
      dataset_release TEXT NOT NULL, dataset_commit TEXT NOT NULL,
      source_file TEXT NOT NULL, source_sha256 TEXT NOT NULL,
      built_at TEXT NOT NULL,
      PRIMARY KEY(item_id, source_kind, source_id));
CREATE VIEW v_items AS SELECT id,name,item_class,quality,sell_price_copper,
      starts_quest,wowhead,source_db,source_table,source_id,built_at FROM r_items;
CREATE VIEW v_npcs AS SELECT id,name,zone,faction,source_db,source_table,
      source_id,built_at FROM r_npcs;
CREATE VIEW v_quests AS SELECT id,name,quest_level,required_level,faction,zone,
      start_npc,end_npc,wowhead,source_db,source_table,source_id,built_at,
      start_where,end_where FROM r_quests;

CREATE TABLE items (
        id INTEGER PRIMARY KEY, name TEXT, hidden INTEGER, junk INTEGER,
        quality INTEGER, quality_name TEXT, item_level INTEGER, required_level INTEGER,
        item_class TEXT, subclass TEXT, slot TEXT, inventory_type INTEGER,
        classes TEXT, class_mask INTEGER, bonding TEXT, is_unique INTEGER,
        speed REAL, min_damage INTEGER, max_damage INTEGER, dps REAL, dps_approx INTEGER,
        armor INTEGER, agility INTEGER, strength INTEGER, stamina INTEGER, intellect INTEGER, spirit INTEGER, attack_power INTEGER, ranged_attack_power INTEGER, hit INTEGER, crit INTEGER, haste INTEGER, spell_power INTEGER, healing INTEGER, spell_damage INTEGER, mp5 INTEGER, defense INTEGER, dodge INTEGER, parry INTEGER, block INTEGER, block_value INTEGER, bonus_armor INTEGER, fire_res INTEGER, frost_res INTEGER, nature_res INTEGER, shadow_res INTEGER, arcane_res INTEGER, other_stats TEXT,
        effects TEXT, item_set TEXT, required_reputation TEXT,
        sell_price_copper INTEGER, buy_price_copper INTEGER, rep_rank TEXT, starts_quest INTEGER,
        description TEXT, wowhead TEXT, estimated INTEGER, source_types TEXT, source_summary TEXT, level_hint INTEGER);
CREATE TABLE npcs (id INTEGER PRIMARY KEY, name TEXT, title TEXT, min_level INTEGER, max_level INTEGER,
        elite INTEGER, zone TEXT, friendly_to TEXT, faction TEXT);
CREATE TABLE quests (id INTEGER PRIMARY KEY, name TEXT, quest_level INTEGER, required_level INTEGER,
        faction TEXT, classes TEXT, zone TEXT, repeatable INTEGER, start_npc TEXT, end_npc TEXT, wowhead TEXT,
        start_where TEXT, end_where TEXT);
CREATE TABLE item_sources (item_id INTEGER, kind TEXT, source_id INTEGER, name TEXT,
        min_level INTEGER, max_level INTEGER, zone TEXT, extra TEXT, chance REAL);
-- The item-set surface's tables, in the KB's own shape: every id is text, and
-- `item_ids_json` is a JSON array of item ids rather than a join table.
CREATE TABLE db2_item_sets (set_id TEXT, name TEXT, required_skill TEXT,
        required_skill_rank TEXT, item_ids_json TEXT, source TEXT, build TEXT,
        generated_at TEXT);
CREATE TABLE db2_item_set_spells (set_id TEXT, spell_id TEXT, threshold TEXT,
        spell_name TEXT, source TEXT, build TEXT, generated_at TEXT);
CREATE TABLE db2_skill_lines (skill_line_id TEXT, name TEXT, description TEXT,
        category_id TEXT, parent_id TEXT, source TEXT, build TEXT, generated_at TEXT);
CREATE TABLE db2_spells (spell_id TEXT, name TEXT, subtext TEXT, description TEXT,
        duration_ms TEXT, cooldown_ms TEXT, base_level TEXT, max_level TEXT,
        category_id TEXT, category_name TEXT, dispel TEXT, mechanic TEXT,
        source TEXT, build TEXT, generated_at TEXT);
-- The spell page's effect rows, in the KB's own shape: every column is text,
-- `effect_item_id = '0'` names no item, and a radius column does not exist in
-- this build (the page's Radius column appears only when one does).
CREATE TABLE db2_spell_effects (spell_id TEXT, effect_index TEXT, effect_type TEXT,
        effect_item_id TEXT, base_points TEXT, misc_value_0 TEXT, misc_value_1 TEXT,
        source TEXT, build TEXT, generated_at TEXT);
"""

ITEMS = [
    {
        "id": 868, "name": "Ardent Custodian", "hidden": 0, "junk": 0, "quality": 4,
        "quality_name": "Epic", "item_level": 43, "required_level": 38,
        "item_class": "Weapon", "subclass": "One-Handed Mace", "slot": "Main Hand",
        "inventory_type": 21, "class_mask": -1, "bonding": "Binds when equipped",
        "speed": 2.1, "min_damage": 48, "max_damage": 90, "dps": 32.86,
        "defense": 5, "effects": "Equip: Increased Defense +5.",
        "sell_price_copper": 21532, "buy_price_copper": 107664,
        "wowhead": "https://www.wowhead.com/forever/item=868",
        "estimated": 1, "source_types": "drop",
        "source_summary": ("Drop: Brontus (lvl 27 rare elite, The Barrens, 1.28%); "
                           "Morgaine the Sly (lvl 10, Elwynn Forest, 3.5%)"),
        "level_hint": 38,
    },
    {
        "id": 13349, "name": "Scepter of the Unholy", "hidden": 0, "junk": 0,
        "quality": 3, "quality_name": "Rare", "item_level": 63, "required_level": 58,
        "item_class": "Weapon", "subclass": "One-Handed Mace", "slot": "Main Hand",
        "inventory_type": 21, "class_mask": -1, "bonding": "Binds when picked up",
        "speed": 2.4, "min_damage": 61, "max_damage": 114, "dps": 36.46,
        "sell_price_copper": 41386, "buy_price_copper": 206934,
        "wowhead": "https://www.wowhead.com/forever/item=13349",
        "estimated": 1, "source_types": "drop",
        "source_summary": "Drop: Stratholme rares.",
        "level_hint": 58,
    },
    {
        "id": 117, "name": "Tough Jerky", "hidden": 0, "junk": 0, "quality": 1,
        "quality_name": "Common", "item_level": 5, "required_level": 1,
        "item_class": "Consumable", "subclass": "Food & Drink",
        "slot": "Non-equippable", "class_mask": -1,
        "effects": "Use: Restores X health over 18 sec. Must remain seated while eating.",
        "sell_price_copper": 1, "buy_price_copper": 25,
        "wowhead": "https://www.wowhead.com/forever/item=117",
        "source_types": "vendor,object,container,crafted",
        "source_summary": "Vendor: Archibald Kava, Tirisfal Glades; Varia Hardhide, Mulgore",
        "level_hint": 5,
    },
    {
        "id": 19019, "name": "Thunderfury, Blessed Blade of the Windseeker",
        "hidden": 0, "junk": 0, "quality": 5, "quality_name": "Legendary",
        "item_level": 80, "required_level": 60, "item_class": "Weapon",
        "subclass": "One-Handed Sword", "slot": "One-Hand", "inventory_type": 13,
        "class_mask": -1, "bonding": "Binds when picked up", "is_unique": 1,
        "speed": 1.9, "min_damage": 82, "max_damage": 153, "dps": 61.84,
        "dps_approx": 1, "agility": 5, "stamina": 8, "fire_res": 8, "nature_res": 9,
        "effects": ("Chance on hit: Blasts your enemy with lightning, dealing 300 "
                    "Nature damage and then jumping to additional nearby enemies. "
                    "Each jump reduces that victim's Nature resistance by 25. "
                    "Affects 5 targets."),
        "sell_price_copper": 255355, "buy_price_copper": 1276777,
        "wowhead": "https://www.wowhead.com/forever/item=19019",
        "source_types": "quest",
        "source_summary": ("Quest: Rise, Thunderfury! (lvl 60, Legendary, Both; "
                           "from the item Dormant Wind Kissed Blade)"),
        "level_hint": 60,
    },
    {
        "id": 17802, "name": "Thunderfury, Blessed Blade of the Windseeker DEPRECATED",
        "hidden": 0, "junk": 0, "quality": 5, "quality_name": "Legendary",
        "item_level": 80, "required_level": 100, "item_class": "Weapon",
        "subclass": "One-Handed Sword", "slot": "Main Hand", "class_mask": -1,
        "bonding": "Binds when picked up", "speed": 1.9, "min_damage": 82,
        "max_damage": 153, "dps": 61.84, "dps_approx": 1,
        "sell_price_copper": 255355,
        "wowhead": "https://www.wowhead.com/forever/item=17802",
        "source_types": "drop", "source_summary": "Drop: Brontus (lvl 27, The Barrens, 1.28%)",
        "level_hint": 60,
    },
    {
        "id": 15535, "name": "Wicked Chain Bracers", "hidden": 0, "junk": 0,
        "quality": 2, "quality_name": "Uncommon", "item_level": 29,
        "required_level": 24, "item_class": "Armor", "subclass": "Mail",
        "slot": "Wrist", "inventory_type": 9, "class_mask": -1,
        "bonding": "Binds when equipped", "armor": 85, "sell_price_copper": 1270,
        "buy_price_copper": 6352,
        "wowhead": "https://www.wowhead.com/forever/item=15535",
        "estimated": 1, "source_types": "drop",
        "source_summary": "Drop: Brontus (lvl 27 rare elite, The Barrens, 1.28%)",
        "level_hint": 24,
    },
    {
        # Ordering fixture: its source rows are inserted deliberately out of
        # order, so a missing ORDER BY in search.item_sources() is visible.
        "id": 4242, "name": "Ordering Test Charm", "hidden": 0, "junk": 0,
        "quality": 2, "quality_name": "Uncommon", "item_level": 30,
        "required_level": 25, "item_class": "Armor", "subclass": "Misc",
        "slot": "Trinket", "class_mask": -1, "sell_price_copper": 1500,
        "wowhead": "https://www.wowhead.com/forever/item=4242",
        "source_types": "drop,vendor",
        "source_summary": "Drop and vendor fixture for source ordering",
        "level_hint": 25,
    },
    {
        # A quest-objective item whose only sources are quest-only drops: the
        # shape the KB's upstream builder loses (it discards every negative
        # ChanceOrQuestChance row). Its two rows live in item_source_overlay,
        # which is why the page can show them at all.
        "id": 20028, "name": "Glittering Dust", "hidden": 0, "junk": 0,
        "quality": 1, "quality_name": "Common", "item_level": 1,
        "required_level": 1, "item_class": "Quest", "subclass": "Quest",
        "slot": "Non-equippable", "class_mask": -1, "sell_price_copper": 0,
        "wowhead": "https://www.wowhead.com/forever/item=20028",
        "source_types": "quest", "source_summary": None, "level_hint": None,
    },
    {
        # A nameless row: the live model has 7,500 of these. Search must never
        # emit one, and a query that skips the rowid join cannot tell them apart.
        "id": 2761, "name": None, "hidden": 1, "junk": 1, "quality": None,
    },
    # Set 1's five named pieces, exactly as `db2_item_sets.set_id = '1'` records
    # them (skills 0/0, six ids). Without them the golden set page could only
    # print unknown ids, which is the opposite of what the page draws.
    {"id": 11729, "name": "Savage Gladiator Helm", "hidden": 0, "junk": 0,
     "quality": 3, "quality_name": "Rare", "item_level": 57,
     "required_level": 52, "item_class": "Armor", "subclass": "Mail",
     "slot": "Head", "class_mask": -1, "bonding": "Binds when picked up",
     "sell_price_copper": 18942,
     "wowhead": "https://www.wowhead.com/forever/item=11729",
     "level_hint": 52},
    {"id": 11726, "name": "Savage Gladiator Chain", "hidden": 0, "junk": 0,
     "quality": 4, "quality_name": "Epic", "item_level": 57,
     "required_level": 52, "item_class": "Armor", "subclass": "Mail",
     "slot": "Chest", "class_mask": -1, "bonding": "Binds when picked up",
     "sell_price_copper": 25611,
     "wowhead": "https://www.wowhead.com/forever/item=11726",
     "level_hint": 52},
    {"id": 11728, "name": "Savage Gladiator Leggings", "hidden": 0, "junk": 0,
     "quality": 3, "quality_name": "Rare", "item_level": 57,
     "required_level": 52, "item_class": "Armor", "subclass": "Mail",
     "slot": "Legs", "class_mask": -1, "bonding": "Binds when picked up",
     "sell_price_copper": 23118,
     "wowhead": "https://www.wowhead.com/forever/item=11728",
     "level_hint": 52},
    {"id": 11731, "name": "Savage Gladiator Greaves", "hidden": 0, "junk": 0,
     "quality": 3, "quality_name": "Rare", "item_level": 57,
     "required_level": 52, "item_class": "Armor", "subclass": "Mail",
     "slot": "Feet", "class_mask": -1, "bonding": "Binds when picked up",
     "sell_price_copper": 17508,
     "wowhead": "https://www.wowhead.com/forever/item=11731",
     "level_hint": 52},
    {"id": 11730, "name": "Savage Gladiator Grips", "hidden": 0, "junk": 0,
     "quality": 3, "quality_name": "Rare", "item_level": 57,
     "required_level": 52, "item_class": "Armor", "subclass": "Mail",
     "slot": "Hands", "class_mask": -1, "bonding": "Binds when picked up",
     "sell_price_copper": 15573,
     "wowhead": "https://www.wowhead.com/forever/item=11730",
     "level_hint": 52},
    {
        # Set 1's sixth piece. It exists in `items` with no name — the live row
        # is a shoulder with every other column NULL — so the set page prints
        # `item 277117 — name not recorded in this build` instead of dropping it.
        "id": 277117, "name": None, "hidden": 0, "junk": 0, "quality": None,
        "slot": "Shoulder",
    },
]

NPCS = [
    {"id": 5827, "name": "Brontus", "title": None, "min_level": 27,
     "max_level": 27, "elite": 1, "zone": "The Barrens", "friendly_to": None,
     "faction": "Creature"},
    {"id": 99, "name": "Morgaine the Sly", "title": None, "min_level": 10,
     "max_level": 10, "elite": 0, "zone": "Elwynn Forest",
     "friendly_to": None, "faction": "Defias Brotherhood"},
    {"id": 2113, "name": "Archibald Kava",
     "title": "Cloth & Leather Armor Merchant", "min_level": 5, "max_level": 5,
     "elite": 0, "zone": "Tirisfal Glades", "friendly_to": "H",
     "faction": "Undercity"},
    {"id": 3074, "name": "Varia Hardhide", "title": "Leather Armor Merchant",
     "min_level": 7, "max_level": 7, "elite": 0, "zone": "Mulgore",
     "friendly_to": "H", "faction": "Thunder Bluff"},
]

QUESTS = [
    {"id": 7787, "name": "Rise, Thunderfury!", "quest_level": 60,
     "required_level": 60, "faction": "Both", "zone": "Legendary",
     "start_npc": "the item Dormant Wind Kissed Blade",
     "end_npc": "Highlord Demitrian", "wowhead": None, "repeatable": 0,
     # The live row verbatim: the QuestSort is "Legendary" and the place the
     # page must draw is the KB's own `end_where`. `start_where` is NULL there.
     "start_where": None, "end_where": "Silithus"},
    {"id": 100, "name": "Thunderbrew", "quest_level": 11, "required_level": 9,
     "faction": "Alliance", "zone": "Dun Morogh", "start_npc": "Nori Pridedrift",
     "end_npc": "Nori Pridedrift", "wowhead": None, "repeatable": 0,
     "start_where": "Dun Morogh", "end_where": "Dun Morogh"},
    {
        # The quest page: a repeatable turn-in with counted item objectives, a
        # reputation gain, a required item and one follow-up.
        "id": 868, "name": "The Ardent Errand", "quest_level": 43,
        "required_level": 38, "faction": "Both", "zone": "The Barrens",
        "start_npc": "Brontus", "end_npc": "Brontus", "wowhead": None,
        "repeatable": 1,
        # A quest whose QuestSort is an area: there is no category to draw, and
        # the place is the same name in both columns.
        "start_where": "The Barrens", "end_where": "The Barrens",
    },
]

# The map tables' area names the fixture pages draw, with their live ids. A
# sample of `db2_areas`, not a second vocabulary: the page and the gate both
# ask `r_zones` whether a string is a zone of this build.
ZONES = [
    ("1", "Dun Morogh", "0", "0"),
    ("12", "Elwynn Forest", "0", "0"),
    ("16", "Azshara", "0", "1"),
    ("17", "The Barrens", "0", "1"),
    ("85", "Tirisfal Glades", "0", "0"),
    ("215", "Mulgore", "0", "1"),
    ("331", "Ashenvale", "0", "1"),
    ("405", "Desolace", "0", "1"),
    ("1377", "Silithus", "0", "1"),
    ("1519", "Stormwind City", "0", "0"),
    ("1637", "Orgrimmar", "0", "1"),
    ("1657", "Darnassus", "0", "1"),
]

QUEST_OBJECTIVES = [
    # Stored out of ordinal order on purpose: a query that forgets ORDER BY
    # returns rowid order, which the quest-detail gate then catches.
    (868, 1, "item", 117, "Tough Jerky", 3, "Tough Jerky"),
    (868, 0, "item", 868, "Ardent Custodian", 1, "Ardent Custodian"),
]

QUEST_DETAILS = [
    {
        "quest_id": 868, "xp": 3450, "repeatable": 1, "objective_text": None,
        "required_items": [{"id": 117, "name": "Tough Jerky"}],
        "reputation": [{"id": 470, "faction": "Ratchet", "value": 250}],
        "pre": [],
        "next": [{"id": 7787, "name": "Rise, Thunderfury!"}],
        "source": ["fixture"],
        # The client's own quest record. The stale entry is the merge wording
        # that record displaced, so the page proves it quotes the loser rather
        # than dropping it.
        "description": ("Brontus has chewed his way through the Barrens and "
                        "wants three Tough Jerky before the kodo smell it."),
        "completion_text": "Hand the jerky over before the kodo smell it.",
        "flags": 0,
        "provided_items": [{"id": 117, "count": 3}],
        "client_build": "1.60.1.71139",
        "facts_source": "client/1.60.1.71139",
        "stale": {
            "objective_text": "Bring the jerkies to Brontus, three of them.",
            # The world dump's wording, displaced by the client's. Proves the
            # page quotes a fact-level loser rather than dropping it.
            "description": "The dump says Brontus ate the kodos and wants payback.",
        },
    },
    {
        # A record the client cache never held: the world dump is the only
        # source. Its footer names the dump and carries no client build.
        "quest_id": 100, "xp": 0, "repeatable": 0,
        "objective_text": None,
        "required_items": [], "reputation": [], "pre": [], "next": [],
        "source": ["fixture"],
        # Carries the client's own markup so the page proves it resolves it.
        "description": "The Thunderbrew lager went missing.$B$BFind it, $n.",
        "completion_text": None,
        "flags": 8,
        "provided_items": [],
        "client_build": None,
        "facts_source": "server/TDB_full_world_forever_2026_10_14.sql",
        "stale": {},
    },
]

SOURCES = [
    (868, "drop", 5827, "Brontus", 27, 27, "The Barrens", "rare elite", 1.282),
    (868, "drop", 99, "Morgaine the Sly", 10, 10, "Elwynn Forest", "rare", 3.5),
    # A synthesized aggregate, exactly as the live KB stores one (`source_id = 0`):
    # it is not a creature and must never become a row in a "Dropped by" table.
    (868, "drop", 0, "World drop", 39, 47, None, "191 creatures", 0.0012),
    (868, "vendor", 2113, "Archibald Kava", None, None, "Tirisfal Glades",
     "Cloth & Leather Armor Merchant", None),
    (868, "vendor", 3074, "Varia Hardhide", None, None, "Mulgore",
     "Leather Armor Merchant", None),
    (117, "vendor", 2113, "Archibald Kava", None, None, "Tirisfal Glades",
     "Cloth & Leather Armor Merchant", None),
    (117, "vendor", 3074, "Varia Hardhide", None, None, "Mulgore",
     "Leather Armor Merchant", None),
    (117, "object", 2844, "Battered Chest", None, None, None, None, None),
    (117, "container", 16882, "Battered Junkbox", None, None, None, None, None),
    (117, "crafted", 44950, "Tailoring", 250, None, None,
     "Green Winter Clothes; learned from recipe", None),
    (19019, "quest", 7787, "Rise, Thunderfury!", 60, 60, "Legendary", "Both", None),
    (15535, "quest", 868, "The Ardent Errand", 43, 43, "The Barrens", "Both", None),
    (17802, "drop", 5827, "Brontus", 27, 27, "The Barrens", "rare elite", 1.282),
    (15535, "drop", 5827, "Brontus", 27, 27, "The Barrens", "rare elite", 1.282),
    # Item 4242: stored in an order that matches no correct sort. Expected
    # drops: Zeta Warden (9.5%), alpha beast (2%), Beta Beast (no chance).
    # Expected vendors: alpha vendor (#3999), Alpha Vendor (#4000), zeta
    # Vendor (#4001) — name NOCASE, then source id.
    (4242, "vendor", 4001, "zeta Vendor", None, None, "Orgrimmar", None, None),
    (4242, "drop", 20, "Beta Beast", 30, 30, "Desolace", "rare", None),
    (4242, "vendor", 4000, "Alpha Vendor", None, None, "Stormwind City", None, None),
    (4242, "drop", 10, "Zeta Warden", 28, 28, "Ashenvale", "elite", 9.5),
    (4242, "vendor", 3999, "alpha vendor", None, None, "Darnassus", None, None),
    (4242, "drop", 30, "alpha beast", 26, 26, "The Barrens", "rare", 2.0),
    # The flip reader's own pairs, on item 13349 (Scepter of the Unholy), a
    # page no scanned gate reads:
    # - (99 -> 13349) is a pair the dump also holds, so the flip index's row
    #   replaces this one and the KB's 3.5 travels in the row's `stale`.
    # - (3074 -> 13349) vendor is KB-only: the dump holds no row for it, and
    #   the page must still draw it rather than drop it.
    (13349, "drop", 99, "Morgaine the Sly", 10, 10, "Elwynn Forest", None, 3.5),
    (13349, "vendor", 99, "Morgaine the Sly", 10, 10, "Elwynn Forest", None, None),
    (13349, "vendor", 3074, "Varia Hardhide", None, None, "Mulgore",
     "Leather Armor Merchant", None),
]

SET_BUILD = "1.60.1.71139"

# `db2_item_sets` and its companions. Sets 1 and 421 are the live rows verbatim
# (id 1, "The Gladiator", is the golden page); 9001 and 9002 are synthetic in
# the fixture's own style and name the states the live data has: a piece the KB
# cannot name, a threshold whose spell has no `db2_spells` row, and a set that
# records neither pieces nor bonuses.
ITEM_SETS = [
    {"set_id": "1", "name": "The Gladiator", "required_skill": "0",
     "required_skill_rank": "0",
     "item_ids_json": "[11729, 11726, 11728, 11731, 11730, 277117]",
     "source": "https://wago.tools/db2/ItemSet/csv?build=" + SET_BUILD,
     "build": SET_BUILD, "generated_at": BUILT_AT},
    {"set_id": "421", "name": "Bloodvine Garb", "required_skill": "197",
     "required_skill_rank": "300", "item_ids_json": "[19682, 19683, 19684]",
     "source": "https://wago.tools/db2/ItemSet/csv?build=" + SET_BUILD,
     "build": SET_BUILD, "generated_at": BUILT_AT},
    {"set_id": "9001", "name": "Piece Test Set", "required_skill": "0",
     "required_skill_rank": "0",
     "item_ids_json": "[868, 13349, 999999]",
     "source": "fixture", "build": SET_BUILD, "generated_at": BUILT_AT},
    {"set_id": "9002", "name": "Empty Test Set", "required_skill": "0",
     "required_skill_rank": "0", "item_ids_json": "[]",
     "source": "fixture", "build": SET_BUILD, "generated_at": BUILT_AT},
]

SET_SPELLS = [
    # Set 1's four live thresholds; 9001's second row names a spell with no
    # `db2_spells` row, which is the state the page prints as a fact.
    {"set_id": "1", "threshold": "2", "spell_id": "1301126",
     "spell_name": "Resist Fear 08"},
    {"set_id": "1", "threshold": "3", "spell_id": "9331",
     "spell_name": "Attack Power 20"},
    {"set_id": "1", "threshold": "4", "spell_id": "1301123",
     "spell_name": "Roar of the Crowd"},
    {"set_id": "1", "threshold": "5", "spell_id": "1314795",
     "spell_name": "Increased Critical 1 - All - Gladiator Set"},
    {"set_id": "9001", "threshold": "2", "spell_id": "9331",
     "spell_name": "Attack Power 20"},
    {"set_id": "9001", "threshold": "3", "spell_id": "999999",
     "spell_name": "Spell With No Row"},
]

# The profession a set asks for, by the skill line's own name.
SKILL_LINES = [
    {"skill_line_id": "164", "name": "Blacksmithing", "category_id": "11",
     "parent_id": "0"},
    {"skill_line_id": "165", "name": "Leatherworking", "category_id": "11",
     "parent_id": "0"},
    {"skill_line_id": "197", "name": "Tailoring", "category_id": "11",
     "parent_id": "0"},
]

# Every spell a page draws, copied from the live `db2_spells` row it mirrors.
# 1022 is the golden page (a complete row: rank, level band, duration, cooldown,
# category, dispel and mechanic); 9331 is granted by two sets in this fixture;
# 3759's effect names item 4242, which the fixture can link; 2657's names item
# 2840, which it cannot; 6671 records no effect rows at all (the empty state).
# 999999 is deliberately absent.
#
# The description templates are the live rows too, one per state the spell page
# can reach: 1022 fills `$d` and a cross-spell `$25771d` from the rows below,
# 133 asks for a periodic total (`$o2`) that no row carries so the page names
# the gap instead of printing it, and 437739 is the client's
# `$@spelldesc<id>`, which the page fills with that spell's own description.
SPELLS = [
    {"spell_id": "9331", "name": "Attack Power 20", "subtext": "",
     "description": "+$s1 Attack Power.", "duration_ms": "-1",
     "cooldown_ms": "0", "base_level": "0", "max_level": "0",
     "category_id": "0", "category_name": "", "dispel": "", "mechanic": ""},
    {"spell_id": "1301123", "name": "Roar of the Crowd", "subtext": "",
     "description": "Chance on hit to gain $s1% attack speed."},
    {"spell_id": "1301126", "name": "Resist Fear 08", "subtext": "",
     "description": "Reduces the hit chance of Fear effects against you by $s1%."},
    {"spell_id": "1314795", "name": "Increased Critical 1 - All - Gladiator Set",
     "subtext": "", "description": "Improves your chance to get a critical strike."},
    {"spell_id": "1022", "name": "Blessing of Protection", "subtext": "Rank 1",
     "description": ("A targeted party member is protected from all physical "
                     "attacks for $d, but during that time they cannot attack or "
                     "use physical abilities.  Players may only have one Blessing "
                     "on them per Paladin at any one time.  Applies Forbearance "
                     "for $25771d. Cannot be cast while Forbearance is active."),
     "duration_ms": "6000", "cooldown_ms": "300000", "base_level": "10",
     "max_level": "0", "category_id": "20",
     "category_name": "Invulnerability (Other)", "dispel": "Magic",
     "mechanic": "invulnerable"},
    {"spell_id": "25771", "name": "Forbearance", "subtext": "",
     "description": "", "duration_ms": "60000", "cooldown_ms": "0",
     "base_level": "0", "max_level": "0", "category_id": "0",
     "category_name": "", "dispel": "", "mechanic": ""},
    {"spell_id": "133", "name": "Fireball", "subtext": "Rank 1",
     "description": ("Hurls a fiery ball that causes $s1 Fire damage and an "
                     "additional $o2 Fire damage over $d."),
     "duration_ms": "4000", "cooldown_ms": "0", "base_level": "1",
     "max_level": "5", "category_id": "0", "category_name": "",
     "dispel": "", "mechanic": ""},
    {"spell_id": "437739", "name": "Suppressing Darkness", "subtext": "",
     "description": "$@spelldesc438170", "duration_ms": "0",
     "cooldown_ms": "0", "base_level": "0", "max_level": "0",
     "category_id": "0", "category_name": "", "dispel": "", "mechanic": ""},
    {"spell_id": "438170", "name": "Suppressing Darkness (aura)", "subtext": "",
     "description": ("Balnazzar plunges the cathedral into darkness, silencing "
                     "all players."),
     "duration_ms": "0", "cooldown_ms": "0", "base_level": "0",
     "max_level": "0", "category_id": "0", "category_name": "",
     "dispel": "", "mechanic": ""},
    {"spell_id": "3759", "name": "Embossed Leather Pants", "subtext": "",
     "description": "", "duration_ms": "0", "cooldown_ms": "0",
     "base_level": "0", "max_level": "0", "category_id": "0",
     "category_name": "", "dispel": "", "mechanic": ""},
    {"spell_id": "2657", "name": "Smelt Copper", "subtext": "",
     "description": ("Allows the miner to smelt a chunk of copper ore into a "
                     "copper bar.  Smelting copper requires a forge."),
     "duration_ms": "0", "cooldown_ms": "0", "base_level": "0",
     "max_level": "0", "category_id": "0", "category_name": "",
     "dispel": "", "mechanic": ""},
    {"spell_id": "6671", "name": "Create Scroll", "subtext": "",
     "description": "", "duration_ms": "0", "cooldown_ms": "0",
     "base_level": "0", "max_level": "0", "category_id": "0",
     "category_name": "", "dispel": "", "mechanic": ""},
]

# The effects table's rows, out of effect-index order on purpose: a page that
# forgets ORDER BY would print index 1 first and `spell-page` catches it.
SPELL_EFFECTS = [
    # Fireball's own two rows: a school-damage effect whose base points fill
    # `$s1`, and the periodic aura `$o2` would total if the row carried a tick
    # interval. The page prints both rows and names the total it cannot derive.
    {"spell_id": "133", "effect_index": "1", "effect_type": "6",
     "effect_item_id": "0", "base_points": "1", "misc_value_0": "0",
     "misc_value_1": "0"},
    {"spell_id": "133", "effect_index": "0", "effect_type": "2",
     "effect_item_id": "0", "base_points": "18", "misc_value_0": "0",
     "misc_value_1": "0"},
    {"spell_id": "1022", "effect_index": "1", "effect_type": "6",
     "effect_item_id": "0", "base_points": "0", "misc_value_0": "0",
     "misc_value_1": "0"},
    {"spell_id": "1022", "effect_index": "0", "effect_type": "6",
     "effect_item_id": "0", "base_points": "0", "misc_value_0": "1",
     "misc_value_1": "0"},
    {"spell_id": "9331", "effect_index": "1", "effect_type": "6",
     "effect_item_id": "0", "base_points": "20", "misc_value_0": "0",
     "misc_value_1": "0"},
    {"spell_id": "9331", "effect_index": "0", "effect_type": "6",
     "effect_item_id": "0", "base_points": "20", "misc_value_0": "0",
     "misc_value_1": "0"},
    {"spell_id": "3759", "effect_index": "0", "effect_type": "24",
     "effect_item_id": "4242", "base_points": "1", "misc_value_0": "0",
     "misc_value_1": "0"},
    {"spell_id": "2657", "effect_index": "0", "effect_type": "24",
     "effect_item_id": "2840", "base_points": "1", "misc_value_0": "0",
     "misc_value_1": "0"},
]

COUNTS = {"items": len(ITEMS), "quests": len(QUESTS), "npcs": len(NPCS),
          "objectives": len(QUEST_OBJECTIVES), "rewards": 2,
          "spells": len([row for row in SPELLS if row.get("name")]),
          "sets": len([row for row in ITEM_SETS if row.get("name")])}

# The read model's quest-only drop overlay, shaped exactly as `wow_read_build.py`
# writes it: page vocabulary in `kind`, the dataset's word in `source_kind`, and
# the provenance a page prints on every row. The sha256 is well formed but
# synthetic — the fixture is not the dataset, and a real hash here would claim
# these rows came from those bytes.
OVERLAY_DATASET = "polestar"
OVERLAY_VERSION = "2026.11.2"
OVERLAY_RELEASE = "v0.4.3.1"
OVERLAY_COMMIT = "3862c3dd7b5ecc7770c98711499321f2a0b770db"
OVERLAY_FILE = "forever-db/data/item_source.jsonl"
OVERLAY_SHA256 = hashlib.sha256(b"chat fixture item_source").hexdigest()

OVERLAY = [
    (20028, "drop", "npc", 6198, "Blood Elf Surveyor", "Azshara", 51, 52,
     "quest-only drop", 80.0),
    (20028, "drop", "npc", 6199, "Blood Elf Reclaimer", "Azshara", 52, 53,
     "quest-only drop", 80.0),
    # An object the dataset names and the KB cannot: the page must print an
    # unresolved name rather than an empty cell.
    (20028, "object", "object", 178104, None, None, None, None,
     "quest-only drop", None),
]

# The flip index slice this fixture commits. The real index is gitignored and
# keyed by the dump's sha256 — `loot_vendor_diff.py --export` rebuilds it on
# demand — so the fixture carries a committed slice shaped exactly as the
# writer shapes it: the same schema, the same row fields, the same counts,
# serialized the same way (`_flip_body`). The dump's name and build are the
# pinned dump's; the sha256 values are synthetic, like the overlay's — a real
# hash here would claim these rows came from those bytes.
#
# The slice covers exactly the pairs the flip cases draw, and nothing a
# numbers_gate-scanned page reads:
#
# - (99 -> 13349), a pair the KB also holds: the server's chance is 1.5, a
#   grouped reference row's derived share (3 across 2 rows — the Chance=0
#   formula the writer's `derived_group_match` family reproduces), and the
#   KB's 3.5 travels in `stale` exactly where the writer keeps a displaced
#   percentage.
# - (3074 -> 13349) drops, a pair only the dump holds: the KB never indexed
#   it, and the page draws it with the KB's own name vocabulary resolved.
#   2.5 is likewise a derived share (5 across 2 rows).
# - (99 -> 13349) vendor: the dump's `npc_vendor` row, with the stock columns
#   the KB has no counterpart for.
#
# The (3074 -> 13349) vendor pair is deliberately NOT in the index: the
# knowledge base holds it alone, and the item page must still draw it rather
# than drop it. The rows are one object each, shared between the by-item and
# by-NPC indexes, exactly as the writer shares them.
FLIP_DUMP_FILE = "TDB_full_world_forever_2026_10_14.sql"
FLIP_SHA256 = hashlib.sha256(b"chat fixture flip index").hexdigest()
FLIP_KB_SHA256 = hashlib.sha256(b"chat fixture flip kb").hexdigest()
FLIP_BUILD = "1.60.1.71139"
FLIP_CHECKED_AT = "2026-10-14"

_flip_drop_morgaine = {"npc": 99, "item": 13349, "chance": 1.5,
                       "stale": {"chance": 3.5}}
_flip_drop_varia = {"npc": 3074, "item": 13349, "chance": 2.5}
_flip_vendor_morgaine = {"vendor": 99, "item": 13349, "maxcount": 2,
                         "incrtime": 600, "extended_cost": 0, "type": 1}

FLIP_INDEX = {
    "schema": "notthott-server-flip/1",
    "source": {
        "dump": {"file": FLIP_DUMP_FILE, "sha256": FLIP_SHA256, "bytes": 0},
        "kb": {"file": "wow_forever.db", "sha256": FLIP_KB_SHA256},
        "build": FLIP_BUILD,
        "dump_build": None,
        "content_checked_at": FLIP_CHECKED_AT,
    },
    "tables": {},
    "drops": {
        "by_item": {"13349": [_flip_drop_morgaine, _flip_drop_varia]},
        "by_npc": {"99": [_flip_drop_morgaine], "3074": [_flip_drop_varia]},
        "rows": 2,
        "pairs": 2,
        "items": 1,
        "npcs": 2,
        "quest_required_rows": 0,
        "quest_required_pairs": 0,
        "stale_pairs": 1,
        "missing_reference_entries": [],
        "reference_chain_entries": [],
        "other_item_type_rows": 0,
    },
    "vendor": {
        "by_item": {"13349": [_flip_vendor_morgaine]},
        "by_vendor": {"99": [_flip_vendor_morgaine]},
        "rows": 1,
        "vendors": 1,
        "items": 1,
        "maxcount_rows": 1,
        "incrtime_rows": 1,
        "extended_cost_rows": 0,
    },
}


def _insert(conn, table, rows):
    if not rows:
        return
    columns = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    placeholders = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
    conn.executemany(sql, [[row.get(column) for column in columns] for row in rows])


def build(path=DB):
    path = Path(path)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(DDL)
        _insert(conn, "items", ITEMS)
        _insert(conn, "npcs", NPCS)
        conn.executemany(
            "INSERT INTO quests (id, name, quest_level, required_level, faction, "
            "zone, repeatable, start_npc, end_npc, wowhead, start_where, end_where) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [[q["id"], q["name"], q["quest_level"], q["required_level"],
              q["faction"], q["zone"], q["repeatable"], q["start_npc"],
              q["end_npc"], q["wowhead"], q["start_where"], q["end_where"]]
             for q in QUESTS],
        )
        conn.executemany(
            "INSERT INTO item_sources (item_id, kind, source_id, name, min_level, "
            "max_level, zone, extra, chance) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            SOURCES,
        )
        _insert(conn, "db2_item_sets", ITEM_SETS)
        _insert(conn, "db2_item_set_spells", SET_SPELLS)
        _insert(conn, "db2_skill_lines", SKILL_LINES)
        for spell in SPELLS:
            spell.setdefault("source", "https://wago.tools/db2/SpellName/csv?build="
                             + SET_BUILD)
            spell.setdefault("build", SET_BUILD)
            spell.setdefault("generated_at", BUILT_AT)
        for effect in SPELL_EFFECTS:
            effect.setdefault("source",
                              "https://wago.tools/db2/SpellEffect/csv?build="
                              + SET_BUILD)
            effect.setdefault("build", SET_BUILD)
            effect.setdefault("generated_at", BUILT_AT)
        _insert(conn, "db2_spells", SPELLS)
        _insert(conn, "db2_spell_effects", SPELL_EFFECTS)
        conn.executemany(
            "INSERT INTO item_source_overlay (item_id, kind, source_kind, "
            "source_id, name, zone, min_level, max_level, extra, chance, "
            "dataset, dataset_version, dataset_release, dataset_commit, "
            "source_file, source_sha256, built_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [row + (OVERLAY_DATASET, OVERLAY_VERSION, OVERLAY_RELEASE,
                    OVERLAY_COMMIT, OVERLAY_FILE, OVERLAY_SHA256, BUILT_AT)
             for row in OVERLAY],
        )
        r_items = [row for row in ITEMS if row.get("name")]
        conn.executemany(
            "INSERT INTO r_items (id, name, item_class, quality, sell_price_copper, "
            "starts_quest, wowhead, source_db, source_table, source_id, built_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [[row["id"], row["name"], row.get("item_class"), row.get("quality"),
              row.get("sell_price_copper"), row.get("starts_quest"),
              row.get("wowhead"), "wow_forever.db", "items", row["id"], BUILT_AT]
             for row in ITEMS],
        )
        conn.executemany(
            "INSERT INTO r_npcs (id, name, zone, faction, source_db, source_table, "
            "source_id, built_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [[npc["id"], npc["name"], npc["zone"], npc["faction"],
              "wow_forever.db", "npcs", npc["id"], BUILT_AT] for npc in NPCS],
        )
        conn.executemany(
            "INSERT INTO r_quests (id, name, quest_level, required_level, faction, "
            "zone, start_npc, end_npc, wowhead, source_db, source_table, source_id, "
            "built_at, start_where, end_where) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [[q["id"], q["name"], q["quest_level"], q["required_level"],
              q["faction"], q["zone"], q["start_npc"], q["end_npc"],
              q["wowhead"], "wow_forever.db", "quests", q["id"], BUILT_AT,
              q["start_where"], q["end_where"]]
             for q in QUESTS],
        )
        conn.executemany(
            "INSERT INTO r_zones (area_id, name, parent_area_id, continent_id, "
            "built_at) VALUES (?, ?, ?, ?, ?)",
            [[int(area_id), name, int(parent), int(continent), BUILT_AT]
             for area_id, name, parent, continent in ZONES],
        )
        # The search's spell and set rows, mirrored from the KB tables exactly
        # as `wow_read_build.py` mirrors them: named rows only, ids cast to the
        # integers their routes take, a set's profession resolved by skill line.
        skills = {row["skill_line_id"]: row["name"] for row in SKILL_LINES}
        conn.executemany(
            "INSERT INTO r_spells (id, name, subtext, category_name, built_at) "
            "VALUES (?, ?, ?, ?, ?)",
            [[int(spell["spell_id"]), spell["name"], spell.get("subtext"),
              spell.get("category_name"), BUILT_AT]
             for spell in SPELLS if spell.get("name")],
        )
        conn.executemany(
            "INSERT INTO r_sets (id, name, profession, pieces, built_at) "
            "VALUES (?, ?, ?, ?, ?)",
            [[int(item_set["set_id"]), item_set["name"],
              (skills.get(item_set.get("required_skill") or "")
               if item_set.get("required_skill") not in (None, "", "0") else None),
              len(json.loads(item_set.get("item_ids_json") or "[]")), BUILT_AT]
             for item_set in ITEM_SETS if item_set.get("name")],
        )
        conn.executemany(
            "INSERT INTO r_quest_objectives (quest_id, ordinal, kind, target_id, "
            "target_name, count, text, built_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [row + (BUILT_AT,) for row in QUEST_OBJECTIVES],
        )
        conn.executemany(
            "INSERT INTO r_quest_detail (quest_id, xp, repeatable, objective_text, "
            "required_items, reputation, pre, next, source, built_at, description, "
            "completion_text, flags, provided_items, client_build, stale, "
            "facts_source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [[row["quest_id"], row["xp"], row["repeatable"], row["objective_text"],
              json.dumps(row["required_items"], sort_keys=True),
              json.dumps(row["reputation"], sort_keys=True),
              json.dumps(row["pre"], sort_keys=True),
              json.dumps(row["next"], sort_keys=True),
              json.dumps(row["source"], sort_keys=True), BUILT_AT,
              row.get("description"), row.get("completion_text"), row.get("flags"),
              json.dumps(row.get("provided_items") or [], sort_keys=True),
              row.get("client_build"),
              json.dumps(row["stale"], sort_keys=True) if row.get("stale") else None,
              row.get("facts_source")]
             for row in QUEST_DETAILS],
        )
        # Rewards are derived from the quest-kind source rows, exactly as the
        # live read model derives them, so the fixture cannot drift from it.
        conn.execute(
            "INSERT OR IGNORE INTO r_quest_rewards (quest_id, item_id, name, effect, "
            "built_at) SELECT s.source_id, s.item_id, i.name, i.effects, ? "
            "FROM item_sources s JOIN items i ON i.id = s.item_id "
            "WHERE s.kind = 'quest' ORDER BY s.source_id, s.item_id", (BUILT_AT,))
        conn.execute("CREATE VIRTUAL TABLE items_fts USING fts5(name, tokenize='trigram', content='')")

        conn.execute("CREATE VIRTUAL TABLE quests_fts USING fts5(name, tokenize='trigram', content='')")
        conn.execute("CREATE VIRTUAL TABLE npcs_fts USING fts5(name, tokenize='trigram', content='')")
        conn.execute("CREATE VIRTUAL TABLE spells_fts USING fts5(name, tokenize='trigram', content='')")
        conn.execute("CREATE VIRTUAL TABLE sets_fts USING fts5(name, tokenize='trigram', content='')")
        conn.execute("INSERT INTO items_fts(rowid, name) SELECT id, name FROM r_items")
        conn.execute("INSERT INTO quests_fts(rowid, name) SELECT id, name FROM r_quests")
        conn.execute("INSERT INTO npcs_fts(rowid, name) SELECT id, name FROM r_npcs")
        conn.execute("INSERT INTO spells_fts(rowid, name) SELECT id, name FROM r_spells")
        conn.execute("INSERT INTO sets_fts(rowid, name) SELECT id, name FROM r_sets")
        conn.executemany(
            "INSERT INTO read_model_meta (key, value) VALUES (?, ?)",
            [("built_at", BUILT_AT), ("source_db", "fixture"),
             ("source_mtime", "0"), ("source_sha256", "fixture"),
             ("build", "1.60.1.71139"), ("objectives_checked_at", BUILT_AT),
             ("client_build", "1.60.1.71139"),
             ("client_attribution", "Data from Efficient Games "
              "(https://efficient.games), licensed under CC BY 4.0."),
             ("counts", json.dumps(COUNTS, sort_keys=True))],
        )
        conn.commit()
        print(f"built {path}")
        print(f"  items {len(ITEMS)} (named {len(r_items)}), quests {len(QUESTS)}, "
              f"npcs {len(NPCS)}, spells {COUNTS['spells']}, "
              f"sets {COUNTS['sets']}, sources {len(SOURCES)}")
    finally:
        conn.close()
    # The flip index slice, serialized exactly as `loot_vendor_diff.py`'s
    # writer serializes it (`_flip_body`): compact separators, no ASCII
    # escaping, one trailing newline.
    flip_path = HERE / "flip-index.json"
    flip_path.write_text(
        json.dumps(FLIP_INDEX, separators=(",", ":"), ensure_ascii=False)
        + "\n", encoding="utf-8", newline="")
    print(f"built {flip_path}")


if __name__ == "__main__":
    build()
