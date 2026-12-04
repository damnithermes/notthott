#!/usr/bin/env python3
"""Tests for the cast's look producer: the rules, and the refusals.

`looks.py` is the one place a cast member's appearance is decided. What it must
never do is as important as what it must: it may not pick a choice whose own
requirement row forbids it, it may not dress a class in armour it cannot wear,
and it may not invent a look when the tables cannot answer.

The fixture below is synthetic — a handful of rows with the same columns as the
1.60.1.71139 export — so these tests run without the 49 GB client. The real
tables are exercised by `looks.py --check` against the committed
`character_looks.json`.

Run: python3 wow-sync/router/scripts/test_avatars_looks.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "avatars"))
import looks  # noqa: E402  (the module under test)

BUILD = "1.60.1.71139"

# Every table the producer opens, with a header close enough to the export to
# make a missing column a test failure rather than a silent zero.
HEADERS = {
    "ChrRaces": ["ID", "Name_lang"],
    "ChrModel": ["ID", "Sex", "CharComponentTextureLayoutID"],
    "ChrCustomizationOption": ["ID", "Name_lang", "ChrModelID", "OrderIndex",
                               "SecondaryOrderIndex", "Requirement", "Flags", "OptionType"],
    "ChrCustomizationChoice": ["ID", "ChrCustomizationOptionID", "ChrCustomizationReqID",
                               "UiOrderIndex", "OrderIndex", "Flags"],
    "ChrCustomizationElement": ["ID", "ChrCustomizationChoiceID",
                                "ChrCustomizationGeosetID", "ChrCustomizationMaterialID"],
    "ChrCustomizationGeoset": ["ID", "GeosetType", "GeosetID", "Modifier"],
    "ChrCustomizationReq": ["ID", "ReqType", "ClassMask", "RegionGroupMask",
                            "ReqAchievementID", "ReqQuestID", "OverrideArchive",
                            "ReqItemModifiedAppearanceID", "RaceMasks_0", "RaceMasks_1"],
    "Item": ["ID", "ClassID", "SubclassID", "InventoryType", "IconFileDataID"],
    "ItemSparse": ["ID", "Display_lang", "RequiredLevel", "ItemLevel",
                   "OverallQualityID", "AllowableClass"],
    "ItemAppearance": ["ID", "DisplayType", "ItemDisplayInfoID"],
    "ItemModifiedAppearance": ["ID", "ItemID", "ItemAppearanceID", "OrderIndex"],
}

ROWS = {
    "ChrRaces": [[1, "Human"], [2, "Orc"]],
    # Models 1 and 3 only: a female human is model 2, which this fixture does
    # not ship, so the "cannot resolve" path has a real case to walk.
    "ChrModel": [[1, 0, 103], [3, 0, 105]],
    "ChrCustomizationOption": [
        [9, "Skin Color", 1, 0, 0, 0, 0, 0],
        [10, "Face", 1, 1, 1, 0, 0, 0],
        [463, "Eye Color", 1, 2, 2, 0, 0, 0],
        [11, "Skin Type", 1, 3, 3, 0, 0, 0],
        [12, "Hair Style", 1, 4, 4, 0, 0, 0],
        [15, "Tattoo", 1, 5, 5, 0, 0, 0],
        [16, "Ears", 1, 6, 6, 0, 0, 0],
        [21, "Hair Style", 3, 0, 0, 0, 0, 0],
        [824, "Eye Color", 3, 1, 1, 0, 0, 0],
        [825, "Eye Glow", 3, 2, 2, 0, 0, 0],
        [826, "Tattoo", 3, 3, 3, 0, 0, 0],
    ],
    "ChrCustomizationChoice": [
        # Skin Color: one free choice and one the Death Knight class mask owns.
        [100, 9, 0, 0, 0, 0],
        [101, 9, 10, 1, 1, 0],
        # Face: two free choices.
        [110, 10, 0, 0, 0, 0],
        [111, 10, 0, 1, 1, 0],
        # Eye Color: one NPC-gated choice and two ordinary ones.
        [120, 463, 11, 0, 0, 0],
        [121, 463, 0, 1, 1, 0],
        [122, 463, 0, 2, 2, 0],
        [130, 21, 0, 0, 0, 0],
        # Skin Type: one ordinary choice and one only the alternate client has.
        [150, 11, 14, 0, 0, 0],
        [151, 11, 0, 1, 1, 0],
        # Hair Style: one free choice and one masked to Orc (race 2, bit 1).
        [152, 12, 15, 0, 0, 0],
        [153, 12, 0, 1, 1, 0],
        # Tattoo (human): a choice gated on a client region alone.
        [158, 15, 18, 0, 0, 0],
        # Ears: the only choice needs the alternate client.
        [157, 16, 14, 0, 0, 0],
        # Orc Eye Color: the only choice needs an achievement nobody holds.
        [140, 824, 12, 0, 0, 0],
        # Orc Eye Glow: the only choice is NPC-gated, so the axis is unresolved.
        [141, 825, 13, 0, 0, 0],
        # Orc Tattoo: one choice masked to Orc, one masked to Dwarf (race 3).
        [155, 826, 15, 0, 0, 0],
        [156, 826, 17, 1, 1, 0],
    ],
    "ChrCustomizationElement": [[1, 100, 0, 0]],
    "ChrCustomizationGeoset": [[1, 0, 0, 0]],
    "ChrCustomizationReq": [
        [10, 1, 32, 0, 0, 0, -1, 0, -1, -1],       # class 32 only: the Death Knight mask
        [11, 2, -1, 0, 0, 0, -1, 0, -1, -1],       # ReqType 2 (NPC): a player holds no such flag
        [12, 1, -1, 0, 5000, 0, -1, 0, -1, -1],    # class-legal but needs achievement 5000
        [13, 2, -1, 0, 0, 0, -1, 0, -1, -1],       # ReqType 2 again, and it gates the axis alone
        [14, 3, -1, 0, 0, 0, 1, 0, -1, -1],        # OverrideArchive 1: the alternate client
        [15, 3, -1, 0, 0, 0, -1, 0, 2, 0],         # RaceMasks_0 2 = race 2 (Orc)
        [17, 3, -1, 0, 0, 0, -1, 0, 4, 0],         # RaceMasks_0 4 = race 3 (Dwarf)
        [18, 3, -1, 16, 0, 0, -1, 0, -1, -1],      # RegionGroupMask 16: region 5's client
    ],
    # Plate, cloth, mail and leather, so proficiency and level both have work.
    "Item": [[200, 4, 4, 5, 0], [201, 4, 1, 5, 0],
             [202, 4, 3, 7, 0], [203, 4, 2, 8, 0], [204, 4, 2, 5, 0]],
    "ItemSparse": [
        [200, "Plate Chest", 40, 50, 4, -1],
        [201, "Cloth Shirt", 20, 25, 2, -1],
        [202, "Mail Legs", 30, 35, 3, -1],
        [203, "Leather Boots", 30, 35, 3, -1],
        [204, "Leather Vest", 20, 22, 2, -1],
    ],
    "ItemAppearance": [[300, 0, 900], [301, 0, 901], [302, 0, 902], [303, 0, 903],
                       [304, 0, 904]],
    "ItemModifiedAppearance": [[400, 200, 300, 0], [401, 201, 301, 0],
                               [402, 202, 302, 0], [403, 203, 303, 0],
                               [404, 204, 304, 0]],
}

CAST = {"members": [
    {"id": "warrior60", "name": "Warrior60", "race": "Human", "gender": "male",
     "class": "Warrior", "level": 60, "gear": "tier", "seed": "aaaa000000000001"},
    {"id": "warrior20", "name": "Warrior20", "race": "Human", "gender": "male",
     "class": "Warrior", "level": 20, "gear": "levelling", "seed": "aaaa000000000002"},
    {"id": "warrior25", "name": "Warrior25", "race": "Human", "gender": "male",
     "class": "Warrior", "level": 25, "gear": "levelling", "seed": "aaaa000000000007"},
    {"id": "rogue20", "name": "Rogue20", "race": "Human", "gender": "male",
     "class": "Rogue", "level": 20, "gear": "levelling", "seed": "aaaa000000000008"},
    {"id": "hunter30", "name": "Hunter30", "race": "Human", "gender": "male",
     "class": "Hunter", "level": 30, "gear": "levelling", "seed": "aaaa000000000009"},
    {"id": "hunter45", "name": "Hunter45", "race": "Human", "gender": "male",
     "class": "Hunter", "level": 45, "gear": "tier", "seed": "aaaa00000000000a"},
    {"id": "orcwarrior", "name": "Orcwarrior", "race": "Orc", "gender": "male",
     "class": "Warrior", "level": 40, "gear": "tier", "seed": "aaaa000000000003"},
    {"id": "shehuman", "name": "Shehuman", "race": "Human", "gender": "female",
     "class": "Warrior", "level": 60, "gear": "tier", "seed": "aaaa000000000004"},
    {"id": "gnome", "name": "Gnome", "race": "Gnome", "gender": "male",
     "class": "Warrior", "level": 60, "gear": "tier", "seed": "aaaa000000000005"},
    {"id": "paladin", "name": "Paladin", "race": "Human", "gender": "male",
     "class": "Death Knight", "level": 60, "gear": "tier", "seed": "aaaa000000000006"},
]}


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header)]
    for row in rows:
        lines.append(",".join('"' + str(cell).replace('"', '""') + '"' for cell in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def fixture_root(root):
    build = Path(root) / BUILD
    for name, header in HEADERS.items():
        write_csv(build / f"{name}.csv", header, ROWS[name])
    return build


class ProducerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="avatars-looks-")
        cls.tables = looks.Tables(fixture_root(cls._tmp.name))
        cls.document = looks.build(CAST, cls.tables)
        cls.looks = cls.document["looks"]
        cls.refused = cls.document.get("refused") or {}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    # -------------------------------------------------- determinism
    def test_rebuild_is_byte_identical(self):
        """The determinism case: two builds of the same tables are the same bytes."""
        first = looks.render(looks.build(CAST, looks.Tables(fixture_root(self._tmp.name))))
        second = looks.render(looks.build(CAST, looks.Tables(fixture_root(self._tmp.name))))
        self.assertEqual(first, second)
        # Nothing in the document is a clock read or a random draw.
        for forbidden in ("time", "random", "generated_at", "uuid"):
            self.assertNotIn(forbidden, first)

    def test_source_block_names_every_table_and_its_build(self):
        source = self.document["source"]
        self.assertEqual(source["build"], BUILD)
        for name in HEADERS:
            self.assertEqual(source["tables"][name]["build"], BUILD)
            self.assertGreater(source["tables"][name]["rows"], 0)

    # -------------------------------------------------- the game's rules
    def test_a_choice_is_gated_by_its_requirement(self):
        """The Death Knight-masked skin choice is never given to a warrior."""
        skin = self.looks["warrior60"]["axes"]["skin_color"]
        self.assertEqual(skin["choice"], 100)
        self.assertEqual(skin["allowed"], 1)
        options = {c[0] for c in ROWS["ChrCustomizationChoice"]
                   if c[1] == 9 and c[2] != 10}
        self.assertIn(skin["choice"], options)

    def test_npc_gated_choice_is_refused_not_taken(self):
        """An Eye Color whose requirement is ReqType 2 (NPC) is not a player's."""
        eyes = self.looks["warrior60"]["axes"]["eye_color"]
        self.assertIn(eyes["choice"], (121, 122))
        self.assertEqual(eyes["allowed"], 2)

    def test_an_axis_with_only_npc_gated_choices_is_unresolved(self):
        """Orc Eye Glow exists only under a ReqType-2 row: no look, and named."""
        self.assertNotIn("eye_glow", self.looks["orcwarrior"]["axes"])
        self.assertIn("axis:eye_glow", self.looks["orcwarrior"]["unresolved"])

    def test_achievement_gated_axis_is_unresolved_not_guessed(self):
        self.assertNotIn("eye_color", self.looks["orcwarrior"]["axes"])
        self.assertIn("axis:eye_color", self.looks["orcwarrior"]["unresolved"])

    def test_archive_gated_choice_is_refused(self):
        """An OverrideArchive=1 choice is the alternate client's, not the cast's."""
        skin = self.looks["warrior60"]["axes"]["skin_type"]
        self.assertEqual(skin["choice"], 151)
        self.assertEqual(skin["allowed"], 1)
        # The axis whose only choice is archive-gated has no look at all.
        self.assertNotIn("ears", self.looks["warrior60"]["axes"])
        self.assertIn("axis:ears", self.looks["warrior60"]["unresolved"])

    def test_race_masked_choice_is_refused_outside_its_race(self):
        """A choice masked to Orc is not a human's, and the human's mask admits it."""
        hair = self.looks["warrior60"]["axes"]["hair_style"]
        self.assertEqual(hair["choice"], 153)
        self.assertEqual(hair["allowed"], 1)
        tattoo = self.looks["orcwarrior"]["axes"]["tattoo"]
        self.assertEqual(tattoo["allowed"], 1)
        self.assertEqual(tattoo["choice"], 155)

    def test_region_gated_axis_is_unresolved(self):
        """A RegionGroupMask is a client region the cast does not hold."""
        self.assertNotIn("tattoo", self.looks["warrior60"]["axes"])
        self.assertIn("axis:tattoo", self.looks["warrior60"]["unresolved"])

    def test_an_export_without_a_gate_column_is_refused(self):
        """A missing gate column is an error, not one fewer rule to apply."""
        header = [c for c in HEADERS["ChrCustomizationReq"] if c != "OverrideArchive"]
        rows = [[cell for cell, name in zip(row, HEADERS["ChrCustomizationReq"])
                 if name != "OverrideArchive"] for row in ROWS["ChrCustomizationReq"]]
        with tempfile.TemporaryDirectory(prefix="avatars-looks-") as root:
            build = fixture_root(root)
            write_csv(build / "ChrCustomizationReq.csv", header, rows)
            with self.assertRaises(looks.LookError) as caught:
                looks.Tables(build)
        self.assertIn("OverrideArchive", str(caught.exception))

    def test_axes_trace_to_choice_and_option_rows(self):
        for cast_id, look in self.looks.items():
            choices = {c[0]: c[1] for c in ROWS["ChrCustomizationChoice"]}
            for axis, entry in look["axes"].items():
                self.assertEqual(entry["table"], "ChrCustomizationChoice")
                self.assertIn(entry["choice"], choices, f"{cast_id}.{axis}")
                self.assertEqual(choices[entry["choice"]], entry["option"],
                                 f"{cast_id}.{axis} names the wrong option")

    def test_armour_traces_through_appearance_to_a_display(self):
        modified = {row[1]: row[2] for row in ROWS["ItemModifiedAppearance"]}
        displays = {row[0]: row[2] for row in ROWS["ItemAppearance"]}
        for cast_id, look in self.looks.items():
            for slot, entry in look["armour"].items():
                self.assertEqual(entry["table"], "ItemModifiedAppearance")
                self.assertEqual(modified[entry["item"]], entry["appearance"],
                                 f"{cast_id}.{slot}")
                self.assertEqual(displays[entry["appearance"]], entry["display"],
                                 f"{cast_id}.{slot}")
                # Every item is armour the member's level allows.
                sparse = {row[0]: row for row in ROWS["ItemSparse"]}
                self.assertLessEqual(sparse[entry["item"]][2], look["level"])

    def test_proficiency_and_level_decide_the_weight(self):
        """Capped warrior plate; every non-cloth class leather below 40."""
        self.assertEqual(self.looks["warrior60"]["armour"]["chest"]["subclass"], "plate")
        self.assertEqual(self.looks["warrior25"]["armour"]["chest"]["subclass"], "leather")
        self.assertEqual(self.looks["warrior20"]["armour"]["chest"]["subclass"], "leather")
        self.assertEqual(self.looks["rogue20"]["armour"]["chest"]["subclass"], "leather")
        self.assertEqual(self.looks["hunter30"]["armour"]["chest"]["subclass"], "leather")

    def test_mail_class_still_wears_mail_from_forty(self):
        """Hunter 45 clears the 40 bump; its legs are mail, not leather or cloth."""
        self.assertEqual(self.looks["hunter45"]["armour"]["legs"]["subclass"], "mail")

    # -------------------------------------------------- refusals, not defaults
    def test_no_look_when_the_model_is_not_in_the_tables(self):
        self.assertNotIn("shehuman", self.looks)
        self.assertIn("ChrModel 2", self.refused["shehuman"])

    def test_no_look_for_an_unknown_race(self):
        self.assertNotIn("gnome", self.looks)
        self.assertIn("ChrRaces", self.refused["gnome"])

    def test_no_look_for_a_class_outside_the_nine(self):
        self.assertNotIn("paladin", self.looks)
        self.assertIn("nine classes", self.refused["paladin"])

    def test_a_refused_member_is_named_in_the_document(self):
        self.assertEqual(set(self.refused), {"shehuman", "gnome", "paladin"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
