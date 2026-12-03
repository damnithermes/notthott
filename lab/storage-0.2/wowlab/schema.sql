-- characters.db — character state store for WoW Forever
-- Snapshot-scoped: every child row hangs off snapshots.id, so provenance
-- (source, sha256, addon version, client build, capture time) is one join away
-- and never repeated per value.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE characters (
    id         INTEGER PRIMARY KEY,
    slug       TEXT NOT NULL UNIQUE,
    realm      TEXT NOT NULL,
    name       TEXT NOT NULL,
    given      TEXT NOT NULL,        -- first token: the key dumps use before 0.21.4
    surname    TEXT,
    class      TEXT,
    race       TEXT,
    first_seen TEXT NOT NULL,
    last_seen  TEXT NOT NULL
);

-- One row per import. Retained per character up to the retention limit.
CREATE TABLE snapshots (
    id             INTEGER PRIMARY KEY,
    character_id   INTEGER NOT NULL REFERENCES characters(id),
    source         TEXT NOT NULL,              -- hermesaddon | armory | legacy-json
    source_sha256  TEXT,
    source_name    TEXT,                       -- dump file name or armory URL
    addon_version  TEXT,
    client_build   TEXT,
    export_schema  INTEGER,
    captured_at    TEXT,                       -- when the client took it
    imported_at    TEXT NOT NULL,              -- when this store learned it
    complete       INTEGER NOT NULL DEFAULT 1  -- 0 = identity-only snapshot
);
CREATE INDEX idx_snapshots_char ON snapshots(character_id, id DESC);

CREATE TABLE identity (
    snapshot_id       INTEGER PRIMARY KEY REFERENCES snapshots(id) ON DELETE CASCADE,
    level             INTEGER, class TEXT, race TEXT, faction TEXT,
    zone              TEXT, sub_zone TEXT, map_id INTEGER,
    pos_x             REAL, pos_y REAL, bind_location TEXT,
    money_copper      INTEGER,
    xp                INTEGER, xp_max INTEGER, rested_xp INTEGER,
    max_quests        INTEGER, quest_green_range INTEGER,
    played_total_s    INTEGER, played_level_s INTEGER,
    honor             INTEGER, honor_max INTEGER, honor_level INTEGER,
    guild_name        TEXT, guild_rank TEXT, guild_rank_index INTEGER,
    guild_total       INTEGER, guild_online INTEGER,
    resting           INTEGER
);

CREATE TABLE stats (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    value       REAL NOT NULL,
    PRIMARY KEY (snapshot_id, name)
);

CREATE TABLE quests_completed (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    quest_id    INTEGER NOT NULL,
    PRIMARY KEY (snapshot_id, quest_id)
) WITHOUT ROWID;
CREATE INDEX idx_qc_quest ON quests_completed(quest_id);

CREATE TABLE quests_open (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    quest_id    INTEGER NOT NULL,
    title       TEXT, level INTEGER, zone TEXT,
    complete    INTEGER, money INTEGER, xp INTEGER,
    PRIMARY KEY (snapshot_id, quest_id)
) WITHOUT ROWID;

CREATE TABLE quest_objectives (
    snapshot_id INTEGER NOT NULL,
    quest_id    INTEGER NOT NULL,
    idx         INTEGER NOT NULL,
    text        TEXT, have INTEGER, need INTEGER, done INTEGER,
    PRIMARY KEY (snapshot_id, quest_id, idx),
    FOREIGN KEY (snapshot_id, quest_id) REFERENCES quests_open(snapshot_id, quest_id) ON DELETE CASCADE
) WITHOUT ROWID;

CREATE TABLE equipment (
    snapshot_id    INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    slot           TEXT NOT NULL,
    item_id        INTEGER NOT NULL,
    durability     INTEGER, durability_max INTEGER,
    transmog       TEXT,              -- appearance this item is shown as, if any
    appearance     INTEGER,           -- 1 = this character has collected the appearance
    PRIMARY KEY (snapshot_id, slot)
) WITHOUT ROWID;

CREATE TABLE bag_items (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    bag_index   INTEGER NOT NULL,
    slot        INTEGER NOT NULL,
    item_id     INTEGER NOT NULL,
    count       INTEGER NOT NULL,
    PRIMARY KEY (snapshot_id, bag_index, slot)
) WITHOUT ROWID;

CREATE TABLE reputations (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    faction     TEXT NOT NULL,
    standing    TEXT, value INTEGER, floor INTEGER, ceiling INTEGER,
    PRIMARY KEY (snapshot_id, faction)
) WITHOUT ROWID;

CREATE TABLE professions (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    skill_id    INTEGER NOT NULL,
    name        TEXT, rank INTEGER, max_rank INTEGER, kind TEXT,
    PRIMARY KEY (snapshot_id, skill_id)
) WITHOUT ROWID;

CREATE TABLE talents (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    spell_id    INTEGER NOT NULL,
    tree        TEXT, rank INTEGER, max_rank INTEGER,
    PRIMARY KEY (snapshot_id, spell_id)
) WITHOUT ROWID;

CREATE TABLE talent_trees (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    tree        TEXT NOT NULL,
    points      INTEGER NOT NULL,
    PRIMARY KEY (snapshot_id, tree)
) WITHOUT ROWID;

CREATE TABLE talent_totals (
    snapshot_id INTEGER PRIMARY KEY REFERENCES snapshots(id) ON DELETE CASCADE,
    spent INTEGER, unspent INTEGER
);

CREATE TABLE action_bars (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    bar         INTEGER NOT NULL,
    slot        INTEGER NOT NULL,
    kind        TEXT, entry_id INTEGER, name TEXT, bound_key TEXT,
    PRIMARY KEY (snapshot_id, bar, slot)
) WITHOUT ROWID;

CREATE TABLE auras (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    aura_id     INTEGER NOT NULL,
    name        TEXT NOT NULL,
    stacks      INTEGER, expires_at INTEGER,
    PRIMARY KEY (snapshot_id, aura_id, name)
) WITHOUT ROWID;

CREATE TABLE currencies (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    currency_id INTEGER NOT NULL,
    name        TEXT NOT NULL,
    quantity    INTEGER,
    PRIMARY KEY (snapshot_id, currency_id, name)
) WITHOUT ROWID;

CREATE TABLE cooldowns (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    entry_id    INTEGER NOT NULL,
    name        TEXT NOT NULL,
    ready_at    INTEGER, remaining_s INTEGER,
    PRIMARY KEY (snapshot_id, kind, entry_id, name)
) WITHOUT ROWID;

CREATE TABLE guild_members (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    class       TEXT, level INTEGER, rank TEXT, rank_index INTEGER,
    zone        TEXT, online INTEGER,
    PRIMARY KEY (snapshot_id, name)
) WITHOUT ROWID;

CREATE TABLE events (
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    at_epoch    INTEGER NOT NULL,
    kind        TEXT NOT NULL,
    payload     TEXT
);
CREATE INDEX idx_events_snap ON events(snapshot_id, at_epoch);

CREATE TABLE sync_runs (
    id          INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    source_name TEXT,
    source_sha256 TEXT,
    characters  INTEGER,
    ok          INTEGER,
    detail      TEXT
);

-- ---------------------------------------------------------------- reference
-- Static data the client re-emits on every logout. Built once per client build.

CREATE TABLE ref_items (
    client_build   TEXT NOT NULL,
    item_id        INTEGER NOT NULL,
    name           TEXT, type TEXT, sub_type TEXT, class_id INTEGER, subclass_id INTEGER,
    quality        INTEGER, sell_price INTEGER, item_level INTEGER, required_level INTEGER,
    bind_type      INTEGER, equip_loc TEXT,
    stats          TEXT, stat_tokens TEXT,
    damage_min REAL, damage_max REAL, speed REAL, dps REAL,
    PRIMARY KEY (client_build, item_id)
);

-- Descriptions and tooltips are deliberately absent: the client renders them
-- with the character's spell power, transmog and appearance state baked in, so
-- they are views, not facts. See out/REPORT.md.

CREATE TABLE ref_spells (
    client_build TEXT NOT NULL,
    spell_id     INTEGER NOT NULL,
    name         TEXT, rank TEXT,
    PRIMARY KEY (client_build, spell_id)
);

CREATE TABLE ref_talents (
    client_build TEXT NOT NULL,
    spell_id     INTEGER NOT NULL,
    tree         TEXT, name TEXT,
    pos_x INTEGER, pos_y INTEGER, row INTEGER, col INTEGER, max_rank INTEGER,
    PRIMARY KEY (client_build, spell_id)
);

CREATE TABLE ref_legacy_nodes (
    client_build TEXT NOT NULL,
    node_id      INTEGER NOT NULL,
    spell_id     INTEGER, tree TEXT, name TEXT, max_rank INTEGER,
    requires     TEXT, requires_spent INTEGER,
    pos_x INTEGER, pos_y INTEGER, row INTEGER, col INTEGER,
    PRIMARY KEY (client_build, node_id)
);

CREATE TABLE ref_activities (
    client_build    TEXT NOT NULL,
    activity_id     INTEGER NOT NULL,
    name            TEXT, category TEXT, category_id INTEGER, group_id INTEGER,
    min_level INTEGER, min_suggestion INTEGER, max_suggestion INTEGER,
    max_players INTEGER,
    PRIMARY KEY (client_build, activity_id)
);

-- Canonical quest set (polestar). Not build-scoped: it is the importer's gate.
CREATE TABLE ref_quests (
    quest_id       INTEGER PRIMARY KEY,
    title          TEXT,
    level          INTEGER,
    zone           TEXT,
    objective_text TEXT,
    xp             INTEGER,
    sources        TEXT
);

-- ---------------------------------------------------------------- views

CREATE VIEW v_latest AS
SELECT c.id AS character_id, c.slug, MAX(s.id) AS snapshot_id
FROM characters c
JOIN snapshots s ON s.character_id = c.id AND s.complete = 1
GROUP BY c.id;

-- Newest snapshot of any kind, including identity-only armory imports.
CREATE VIEW v_latest_any AS
SELECT c.id AS character_id, c.slug, MAX(s.id) AS snapshot_id
FROM characters c
JOIN snapshots s ON s.character_id = c.id
GROUP BY c.id;

CREATE VIEW v_current_identity AS
SELECT l.slug, c.name, c.surname, c.realm, i.*, s.captured_at, s.source, s.source_name,
       s.source_sha256, s.addon_version, s.client_build
FROM v_latest l
JOIN characters c ON c.id = l.character_id
JOIN identity i ON i.snapshot_id = l.snapshot_id
JOIN snapshots s ON s.id = l.snapshot_id;

CREATE VIEW v_current_quests AS
SELECT l.slug, q.quest_id, r.title, r.level, r.zone
FROM v_latest l
JOIN quests_completed q ON q.snapshot_id = l.snapshot_id
LEFT JOIN ref_quests r ON r.quest_id = q.quest_id;

CREATE VIEW v_quest_resolution AS
SELECT c.slug,
       COUNT(*) AS completed,
       SUM(CASE WHEN r.quest_id IS NULL THEN 1 ELSE 0 END) AS unresolved
FROM characters c
JOIN v_latest l ON l.character_id = c.id
JOIN quests_completed q ON q.snapshot_id = l.snapshot_id
LEFT JOIN ref_quests r ON r.quest_id = q.quest_id
GROUP BY c.id;

CREATE VIEW v_money_history AS
SELECT c.slug, s.captured_at, i.money_copper,
       i.money_copper - LAG(i.money_copper) OVER (PARTITION BY c.id ORDER BY s.id) AS delta_copper
FROM characters c
JOIN snapshots s ON s.character_id = c.id AND s.complete = 1
JOIN identity i ON i.snapshot_id = s.id;
