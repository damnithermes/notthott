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
    "ChrCustomizationReq": ["ID", "ReqType", "ClassMask", "ReqAchievementID",
                            "ReqQuestID", "ReqItemModifiedAppearanceID",
                            "ReqItemAppearanceID"],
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
        [21, "Hair Style", 3, 0, 0, 0, 0, 0],
        [824, "Eye Color", 3, 1, 1, 0, 0, 0],
    ],
    "ChrCustomizationChoice": [
        # Skin Color: one free choice and one the Death Knight class mask owns.
        [100, 9, 0, 0, 0, 0],
        [101, 9, 10, 1, 1, 0],
        # Face: two free choices.
        [110, 10, 0, 0, 0, 0],
        [111, 10, 0, 1, 1, 0],
        # Eye Color: one unevaluable ReqType and two ordinary ones.
        [120, 463, 11, 0, 0, 0],
        [121, 463, 0, 1, 1, 0],
        [122, 463, 0, 2, 2, 0],
        [130, 21, 0, 0, 0, 0],
        # Orc Eye Color: the only choice needs an achievement nobody holds.
        [140, 824, 12, 0, 0, 0],
    ],
    "ChrCustomizationElement": [[1, 100, 0, 0]],
    "ChrCustomizationGeoset": [[1, 0, 0, 0]],
    "ChrCustomizationReq": [
        [10, 1, 32, 0, 0, 0, 0],       # class 32 only: the Death Knight mask
        [11, 2, -1, 0, 0, 0, 0],       # a ReqType this producer cannot evaluate
        [12, 1, -1, 5000, 0, 0, 0],    # class-legal but needs achievement 5000
    ],
    # Plate, cloth, mail and leather, so proficiency and level both have work.
    "Item": [[200, 4, 4, 5, 0], [201, 4, 1, 5, 0],
             [202, 4, 3, 7, 0], [203, 4, 2, 8, 0]],
    "ItemSparse": [
        [200, "Plate Chest", 40, 50, 4, -1],
        [201, "Cloth Shirt", 20, 25, 2, -1],
        [202, "Mail Legs", 30, 35, 3, -1],
        [203, "Leather Boots", 30, 35, 3, -1],
    ],
    "ItemAppearance": [[300, 0, 900], [301, 0, 901], [302, 0, 902], [303, 0, 903]],
    "ItemModifiedAppearance": [[400, 200, 300, 0], [401, 201, 301, 0],
                               [402, 202, 302, 0], [403, 203, 303, 0]],
}

CAST = {"members": [
    {"id": "warrior60", "name": "Warrior60", "race": "Human", "gender": "male",
     "class": "Warrior", "level": 60, "gear": "tier", "seed": "aaaa000000000001"},
    {"id": "warrior20", "name": "Warrior20", "race": "Human", "gender": "male",
     "class": "Warrior", "level": 20, "gear": "levelling", "seed": "aaaa000000000002"},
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

    def test_unevaluable_requirements_are_ranked_last(self):
        """An Eye Color whose gate this producer cannot read is not the first pick."""
        eyes = self.looks["warrior60"]["axes"]["eye_color"]
        self.assertIn(eyes["choice"], (121, 122))
        self.assertEqual(eyes["allowed"], 2)

    def test_achievement_gated_axis_is_unresolved_not_guessed(self):
        self.assertNotIn("eye_color", self.looks["orcwarrior"]["axes"])
        self.assertIn("axis:eye_color", self.looks["orcwarrior"]["unresolved"])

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
        """A capped warrior wears plate; a levelling one wears what the game allows."""
        self.assertEqual(self.looks["warrior60"]["armour"]["chest"]["subclass"], "plate")
        self.assertEqual(self.looks["warrior20"]["armour"]["chest"]["subclass"], "cloth")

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
