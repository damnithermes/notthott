#!/usr/bin/env python3
"""Tests for profession_reagent_diff: the counts, the divergence, the wiring.

The tool exists to answer one question with numbers -- does the profession
database's reagent chain match the client's SpellReagents? -- and to refuse to
call a gap a pass. These tests plant a clean pair, a changed count, a missing
client row, an unknown reagent name, and a client craft the recipe index's own
filter excludes, then assert each lands in its own bucket.

Run: python3 wow-sync/router/scripts/test_profession_reagent_diff.py
"""

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import client_items  # noqa: E402
import profession_reagent_diff as diff  # noqa: E402

BUILD = "9.9.9.99999"
REAGENT_HEADER = (["ID", "SpellID"] + [f"Reagent_{n}" for n in range(8)]
                  + [f"ReagentCount_{n}" for n in range(8)])
SPARSE_HEADER = ["ID", "Display_lang", "OverallQualityID", "ItemLevel"]
SLA_HEADER = ["ID", "SkillLine", "Spell", "TrivialSkillLineRankLow"]
EFFECT_HEADER = ["ID", "Effect", "EffectItemType", "EffectBasePointsF", "SpellID"]
SKILL_HEADER = ["DisplayName_lang", "ID"]


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header)]
    for row in rows:
        lines.append(",".join('"' + str(cell).replace('"', '""') + '"' for cell in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def reagent_row(row_id, spell_id, pairs):
    cells = [row_id, spell_id] + [item for item, _ in pairs] + [0] * (8 - len(pairs))
    counts = [count for _, count in pairs] + [0] * (8 - len(pairs))
    return cells + counts


def build_dir(root):
    """One profession craft, one enchant-style spell, one class spell."""
    here = Path(root) / BUILD
    write_csv(here / "SpellReagents.csv", REAGENT_HEADER, [
        reagent_row(1, 100, [(11, 2), (12, 1)]),
        reagent_row(2, 101, [(11, 5)]),        # profession, creates no item
        reagent_row(3, 102, [(13, 1)]),        # no SkillLineAbility: a class spell
    ])
    write_csv(here / "ItemSparse.csv", SPARSE_HEADER, [
        [11, "Light Leather", 1, 5],
        [12, "Coarse Thread", 1, 1],
        # 13 is absent: the client cannot name it, and must say so.
    ])
    write_csv(here / "SkillLine.csv", SKILL_HEADER, [
        ["Leatherworking", 165], ["Enchanting", 333],
    ])
    write_csv(here / "SkillLineAbility.csv", SLA_HEADER, [
        [1, 165, 100, 1], [2, 333, 101, 1],
    ])
    write_csv(here / "SpellEffect.csv", EFFECT_HEADER, [
        [1, 24, 500, 1, 100],                 # craft 100 makes item 500
    ])
    write_csv(here / "SpellName.csv", ["ID", "Name_lang"], [
        [100, "Handstitched Leather Boots"], [101, "Enchant Boots"],
        [102, "Summon Voidwalker"],
    ])
    return here


def make_db(path, recipes):
    """recipes: [(spell_id, name, profession, output_id, [(item, count, name)])]"""
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE recipes (spell_id INTEGER PRIMARY KEY, name TEXT, profession TEXT,
        skill_tier INTEGER, required_skill INTEGER, skill_source TEXT, tool TEXT,
        cooldown TEXT, cooldown_ms INTEGER, cooldown_source TEXT,
        output_item_id INTEGER, output_item_name TEXT, output_count INTEGER,
        trivial_low INTEGER, trivial_high INTEGER, reagent_count INTEGER,
        source TEXT, build TEXT, generated_at TEXT);
    CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, item_id INTEGER,
        item_name TEXT, count INTEGER, PRIMARY KEY (spell_id, slot));
    """)
    for spell_id, name, profession, output_id, reagents in recipes:
        con.execute(
            "INSERT INTO recipes (spell_id,name,profession,output_item_id,output_count,"
            "reagent_count,build) VALUES (?,?,?,?,1,?,?)",
            (spell_id, name, profession, output_id, len(reagents), BUILD))
        for slot, (item, count, item_name) in enumerate(reagents):
            con.execute("INSERT INTO recipe_reagents VALUES (?,?,?,?,?)",
                        (spell_id, slot, item, item_name, count))
    con.commit()
    con.close()


def make_verified_db(path, recipes):
    """The verified_recipes.db shape: key, spell id, and its own reagents table."""
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE recipes (key TEXT PRIMARY KEY, name TEXT NOT NULL, spell_id INTEGER NOT NULL,
        skill INTEGER, tool TEXT, cooldown TEXT, output_item TEXT NOT NULL,
        output_id INTEGER NOT NULL, output_count INTEGER NOT NULL, status TEXT NOT NULL,
        source_url TEXT NOT NULL, sha256 TEXT NOT NULL, retrieved_at TEXT NOT NULL,
        notes TEXT);
    CREATE TABLE reagents (recipe_key TEXT NOT NULL, item_name TEXT NOT NULL,
        item_id INTEGER NOT NULL, count INTEGER NOT NULL,
        PRIMARY KEY (recipe_key, item_name));
    """)
    for key, name, spell_id, output_id, reagents in recipes:
        con.execute(
            "INSERT INTO recipes (key,name,spell_id,output_item,output_id,output_count,"
            "status,source_url,sha256,retrieved_at) VALUES (?,?,?,?,?,1,'verified','u','h','t')",
            (key, name, spell_id, name, output_id))
        for item_id, count, item_name in reagents:
            con.execute("INSERT INTO reagents VALUES (?,?,?,?)",
                        (key, item_name, item_id, count))
    con.commit()
    con.close()


class StubResolver:
    def __init__(self, names):
        self._names = names

    def name(self, item_id):
        return self._names.get(item_id, client_items.MISS)


class ClientTable(unittest.TestCase):
    def test_slot_gaps_compress_and_encrypted_rows_are_counted(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        here = build_dir(tmp.name)
        record = {"notes": ["SpellReagents: section 1: encrypted with TACT key AB;"
                            " 4 records skipped"]}
        (here / "source.json").write_text(json.dumps(record), encoding="utf-8")
        client, meta = diff.read_client(here)
        self.assertEqual(client[100], [(11, 2), (12, 1)])
        self.assertEqual(meta["rows"], 3)
        self.assertEqual(meta["spells_with_reagents"], 3)
        self.assertEqual(meta["max_slots_used"], 2)
        self.assertEqual(meta["encrypted_rows_skipped"], 4)

    def test_a_table_without_reagent_columns_is_refused_by_name(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        here = Path(tmp.name) / BUILD
        write_csv(here / "SpellReagents.csv", ["ID", "SpellID"], [[1, 2]])
        with self.assertRaises(client_items.ItemTableError):
            diff.read_client(here)


class Database(unittest.TestCase):
    def test_reagents_are_read_in_slot_order(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "wow.db"
        make_db(path, [(100, "Boots", "Leatherworking", 500,
                        [(12, 1, "Coarse Thread"), (11, 2, "Light Leather")])])
        recipes, meta = diff.read_db(path)
        self.assertEqual(meta["recipes"], 1)
        self.assertEqual(meta["reagent_rows"], 2)
        self.assertEqual([r[:2] for r in recipes[100]["reagents"]], [(12, 1), (11, 2)])


class Comparison(unittest.TestCase):
    def setUp(self):
        self.client = {100: [(11, 2), (12, 1)], 101: [(11, 5)]}
        self.recipes = {
            100: {"spell_id": 100, "name": "Boots", "profession": "Leatherworking",
                  "output_item_id": 500, "output_count": 1,
                  "reagents": [(11, 2, "Light Leather"), (12, 1, "Coarse Thread")]},
            101: {"spell_id": 101, "name": "Enchant Boots", "profession": "Enchanting",
                  "output_item_id": 501, "output_count": 1,
                  "reagents": [(11, 5, "Light Leather")]},
            103: {"spell_id": 103, "name": "Unknown Craft", "profession": "Leatherworking",
                  "output_item_id": 503, "output_count": 1,
                  "reagents": [(13, 1, "Mystery")]},
        }
        self.resolver = StubResolver({11: "Light Leather", 12: "Coarse Thread"})

    def test_identical_chains_agree(self):
        result = diff.compare(self.client, self.recipes, self.resolver)
        self.assertEqual(result["compared"], 3)
        self.assertEqual(result["agree"], 2)
        self.assertEqual(result["client_has_no_row"], 1)

    def test_a_changed_count_is_a_divergence_with_both_chains(self):
        self.client[101] = [(11, 4)]
        result = diff.compare(self.client, self.recipes, self.resolver)
        self.assertEqual(result["disagree"], 1)
        row = result["divergences"][0]
        self.assertEqual(row["kind"], "chains_differ")
        self.assertEqual(row["db"], [{"item_id": 11, "count": 5, "name": "Light Leather"}])
        self.assertEqual(row["client"], [{"item_id": 11, "count": 4, "name": "Light Leather"}])
        self.assertEqual(row["db_only"][0]["count"], 5)
        self.assertEqual(row["client_only"][0]["count"], 4)

    def test_a_missing_client_row_is_not_a_pass(self):
        result = diff.compare(self.client, self.recipes, self.resolver)
        self.assertEqual(result["client_has_no_row"], 1)
        row = result["divergences"][0]
        self.assertEqual(row["kind"], "client_has_no_row")
        self.assertEqual(row["client"], [])

    def test_an_unknown_reagent_keeps_the_label(self):
        result = diff.compare(self.client, self.recipes, self.resolver)
        missing = [d for d in result["divergences"] if d["spell_id"] == 103][0]
        self.assertEqual(missing["db"][0]["name"], "unresolved (client)")

    def test_names_report_mismatch_and_miss(self):
        names = diff.check_names(self.recipes, StubResolver(
            {11: "Light Leather", 12: "Coarse Twine"}))
        self.assertEqual(names["rows"], 4)
        self.assertEqual(names["mismatched"], 1)
        self.assertEqual(names["mismatches"][0]["stored"], "Coarse Thread")
        self.assertEqual(names["mismatches"][0]["client"], "Coarse Twine")
        self.assertEqual(names["unresolved"], 1)
        self.assertEqual(names["known_misses"], [13])


class Extras(unittest.TestCase):
    def test_class_spells_enchant_style_and_holes_land_in_separate_buckets(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        here = build_dir(tmp.name)
        client, _ = diff.read_client(here)
        recipes = {100: {"spell_id": 100, "name": "Boots", "profession": "Leatherworking",
                         "output_item_id": 500, "output_count": 1, "reagents": []}}
        extras = diff.classify_extras(client, recipes, here)
        self.assertEqual(extras["spells"], 2)
        self.assertEqual(extras["reasons"]["no_skill_line_ability"], 1)
        self.assertEqual(extras["reasons"]["profession_no_created_item"], 1)
        self.assertEqual(extras["unexpected"], [])
        self.assertEqual(extras["by_profession"], {"Enchanting": 1})
        self.assertEqual([s["name"] for s in extras["samples"]["no_skill_line_ability"]],
                         ["Summon Voidwalker"])

    def test_a_craft_that_creates_an_item_and_is_still_missing_is_unexpected(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        here = build_dir(tmp.name)
        write_csv(here / "SpellEffect.csv", EFFECT_HEADER, [
            [1, 24, 500, 1, 100], [2, 24, 501, 1, 101],
        ])
        client, _ = diff.read_client(here)
        extras = diff.classify_extras(client, {}, here)
        self.assertEqual(len(extras["unexpected"]), 2)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.here = build_dir(self.root)
        self.db = self.root / "wow.db"
        self.verified = self.root / "verified.db"
        make_db(self.db, [(100, "Boots", "Leatherworking", 500,
                           [(11, 2, "Light Leather"), (12, 1, "Coarse Thread")])])
        make_verified_db(self.verified, [("boots", "Boots", 100, 500,
                                          [(11, 2, "Light Leather"),
                                           (12, 1, "Coarse Thread")])])

    def run_tool(self, *extra):
        return diff.main([
            "--tables-root", str(self.root), "--db", str(self.db),
            "--verified", str(self.verified), "--document", *extra,
        ])

    def test_a_clean_chain_exits_zero_and_the_document_says_so(self):
        import contextlib
        import io
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = self.run_tool()
        self.assertEqual(code, 0)
        doc = json.loads(buffer.getvalue())
        self.assertEqual(doc["verdict"], "clean")
        self.assertEqual(doc["diff"]["agree"], 1)
        self.assertEqual(doc["verified"]["agree"], 1)
        self.assertEqual(doc["outputs"]["agree"], 1)

    def test_a_changed_reagent_count_exits_one_and_names_the_recipe(self):
        con = sqlite3.connect(self.db)
        con.execute("UPDATE recipe_reagents SET count=3 WHERE spell_id=100 AND item_id=11")
        con.commit()
        con.close()
        import contextlib
        import io
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = self.run_tool()
        self.assertEqual(code, 1)
        doc = json.loads(buffer.getvalue())
        self.assertEqual(doc["verdict"], "divergent")
        self.assertEqual(doc["diff"]["disagree"], 1)
        self.assertEqual(doc["diff"]["divergences"][0]["name"], "Boots")

    def test_the_report_is_written_with_the_counts(self):
        import contextlib
        import io
        report = self.root / "report.md"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = self.run_tool("--report", str(report))
        self.assertEqual(code, 0)
        text = report.read_text(encoding="utf-8")
        self.assertIn("| agree (same reagents, same counts) | 1 |", text)
        self.assertIn("Verdict: **clean**", text)
        self.assertIn("unexpected", text)

    def test_a_missing_client_table_refuses_by_name(self):
        import contextlib
        import io
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = diff.main(["--tables-root", str(self.root / "absent"),
                              "--db", str(self.db), "--document"])
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(buffer.getvalue())["refused"],
                         "client_table_unavailable")


if __name__ == "__main__":
    unittest.main(verbosity=2)
