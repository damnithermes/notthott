-- The knowledge base's side of the fixture: the same two NPCs, the rows the KB
-- builder wrote, hand-written to match testing/fixtures/loot-vendor/world.sql.
CREATE TABLE `item_sources` (item_id INTEGER, kind TEXT, source_id INTEGER, name TEXT,
        min_level INTEGER, max_level INTEGER, zone TEXT, extra TEXT, chance REAL);
CREATE TABLE `items` (id INTEGER, name TEXT, quality INTEGER);
CREATE TABLE `npcs` (id INTEGER, name TEXT);
INSERT INTO `items` VALUES
(100,'Fixture Cloth',1),
(200,'Fixture Ore',1),
(201,'Fixture Hide',1),
(202,'Fixture Meat',1),
(203,'Fixture Gem',2),
(204,'Fixture Dust',1),
(300,'Fixture Bread',1),
(301,'Fixture Water',1);
INSERT INTO `npcs` VALUES (9001,'Fixture Wolf'),(9002,'Fixture Boar');
INSERT INTO `item_sources` VALUES
(100,'drop',9001,'Fixture Wolf',1,2,'Fixture Zone',NULL,80.874),
(201,'drop',9001,'Fixture Wolf',1,2,'Fixture Zone',NULL,50.0),
(202,'drop',9001,'Fixture Wolf',1,2,'Fixture Zone',NULL,25.0),
(999,'drop',0,'World drop',1,2,NULL,'3 creatures',0.5),
(203,'drop',9002,'Fixture Boar',1,2,'Fixture Zone',NULL,50.0),
(300,'vendor',9002,'Fixture Boar',NULL,NULL,'Fixture Zone',NULL,NULL),
(301,'vendor',9002,'Fixture Boar',NULL,NULL,'Fixture Zone',NULL,NULL);
