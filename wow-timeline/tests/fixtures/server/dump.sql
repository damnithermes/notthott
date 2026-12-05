-- A synthetic world dump for the server-log contract test.
-- It carries only the two tables `server_log` reads: `updates` and `version`.
-- `mysqldump` splits a large table across several INSERT statements, so this
-- fixture does too; the parser must read every one of them.

CREATE TABLE `updates` (
  `name` varchar(200) NOT NULL,
  `hash` char(40) DEFAULT '',
  `state` enum('RELEASED','ARCHIVED') NOT NULL DEFAULT 'RELEASED',
  `timestamp` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `speed` int unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO `updates` VALUES ('2025_01_01_00_world_quests.sql','C','ARCHIVED','2026-10-14 02:15:05',0),('2026_09_01_00_world_vendors.sql','A','RELEASED','2026-10-14 02:15:06',0),('2026_09_02_00_world.sql','B','RELEASED','2026-10-14 02:15:07',0);
INSERT INTO `updates` VALUES ('2026_09_03_00_world_classic_ruins_of_lordaeron_loot.sql','D','RELEASED','2026-10-14 02:15:09',0),('2026_09_03_01_world_classic_vendor_conditions.sql','E','ARCHIVED','2026-10-14 02:15:10',0),('2026_09_03_02_world_classic_paladin_seals.sql','F','RELEASED','2026-10-14 02:15:11',0),('2026_09_03_03_world_classic_hall_of_thanes_instance.sql','G','RELEASED','2026-10-14 02:15:12',0),('2026_09_03_04_world_forever_baseline_01.sql','H','RELEASED','2026-10-14 02:15:13',0);

CREATE TABLE `version` (
  `core_version` varchar(250) NOT NULL DEFAULT '',
  `core_revision` varchar(120) DEFAULT NULL,
  `db_version` varchar(120) DEFAULT NULL,
  `cache_id` int DEFAULT '0',
  PRIMARY KEY (`core_version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO `version` VALUES ('TrinityCore rev. abc+ 2026-10-14','abc+','TDB 9999.1',1);

-- Dump completed on 2026-10-14  2:34:03
