#!/usr/bin/env python3
"""Tests for client_items: one hit, one miss, and the importer wiring.

The resolver's contract is small but the honesty rule behind it is not: an id
the client table cannot answer is labelled `unresolved (client)`, never given a
name. These tests pin both sides — a real row read from the committed
ItemSparse export, and a miss that stays a miss.

Run: python3 wow-sync/router/scripts/test_client_items.py
"""

import datetime
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import client_items  # noqa: E402  (local module under test)
import wow_character_sync as sync  # noqa: E402  (the importer that uses it)

BUILD = "9.9.9.99999"
SPARSE_HEADER = ["ID", "Display_lang", "OverallQualityID", "ItemLevel",
                 "InventoryType", "SellPrice", "BuyPrice", "Stackable",
                 "AllowableClass"]
ITEM_HEADER = ["ID", "ClassID", "SubclassID", "IconFileDataID"]


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header)]
    for row in rows:
        lines.append(",".join('"' + str(cell).replace('"', '""') + '"' for cell in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def fixture_root(root):
    """A one-hit, one-empty-name, one-zero-id ItemSparse table plus its Item join."""
    build = Path(root) / BUILD
    write_csv(build / "ItemSparse.csv", SPARSE_HEADER, [
        [100, "Worn Greatsword", 1, 5, 17, 20, 104, 1, -1],
        [101, "", 0, 0, 0, 0, 0, 1, -1],          # zero-filled: an encrypted chunk
        [0, "Should never resolve", 1, 1, 0, 1, 1, 1, -1],
        [102, "Hearthstone", 1, 1, 0, 0, 0, 1, -1],
    ])
    write_csv(build / "Item.csv", ITEM_HEADER, [
        [100, 2, 8, 12345],
    ])
    return build


class FixtureTable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.build = fixture_root(self.root)
        self.resolver = client_items.ItemResolver.load(tables_root=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_hit_returns_name_quality_and_item_level(self):
        item = self.resolver.describe(100)
        self.assertTrue(item["resolved"])
        self.assertEqual(item["name"], "Worn Greatsword")
        self.assertEqual(item["quality"], 1)
        self.assertEqual(item["item_level"], 5)
        self.assertEqual(item["inventory_type"], 17)
        self.assertEqual(item["sell_price"], 20)

    def test_item_join_adds_class_subclass_and_icon(self):
        item = self.resolver.lookup(100)
        self.assertIsNotNone(item)
        self.assertEqual(item["class_id"], 2)
        self.assertEqual(item["subclass_id"], 8)
        self.assertEqual(item["icon_file_data_id"], 12345)

    def test_miss_is_labelled_not_blank(self):
        self.assertIsNone(self.resolver.lookup(999999999))
        self.assertEqual(self.resolver.name(999999999), client_items.MISS)
        missing = self.resolver.describe(999999999)
        self.assertFalse(missing["resolved"])
        self.assertEqual(missing["name"], "unresolved (client)")
        for bad in (None, "abc", 0):
            self.assertEqual(self.resolver.name(bad), client_items.MISS)

    def test_empty_name_row_and_zero_id_are_not_rows(self):
        # An encrypted chunk reads back zero-filled; the zero id is filler.
        self.assertEqual(self.resolver.name(101), client_items.MISS)
        self.assertEqual(self.resolver.name(0), client_items.MISS)
        self.assertEqual(len(self.resolver), 2)
        self.assertEqual(self.resolver.stats()["unnamed_rows"], 1)
        self.assertEqual(self.resolver.stats()["zero_id_rows"], 1)

    def test_header_contract_is_checked(self):
        # Newer than the fixture build, so find_build_dir selects it.
        build = self.root / "9.9.9.100000"
        write_csv(build / "ItemSparse.csv", ["ID", "Display_lang"], [[1, "No item level"]])
        with self.assertRaises(client_items.ItemTableError):
            client_items.ItemResolver.load(tables_root=self.root)

    def test_build_hint_accepts_the_dump_s_last_component(self):
        self.assertEqual(client_items.find_build_dir("99999", self.root), self.build)
        with self.assertRaises(client_items.ItemTableError):
            client_items.find_build_dir("12345", self.root)


class DocumentContract(unittest.TestCase):
    """`--document` is the machine contract another module runs and parses."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        fixture_root(self.root)
        self.argv = ["--tables-root", str(self.root), "--document", "--id", "100"]

    def document(self, *extra):
        import io
        from contextlib import redirect_stdout
        command = list(extra) + ["--document", "--id", "100"]
        if "--tables-root" not in extra:
            command += ["--tables-root", str(self.root)]
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = client_items.main(command)
        body = stream.getvalue().strip()
        self.assertTrue(body, "the contract printed nothing")
        return code, __import__("json").loads(body)

    def test_a_hit_is_one_document_with_the_build_and_the_row(self):
        code, document = self.document()
        self.assertEqual(code, 0)
        self.assertTrue(document["ok"])
        self.assertEqual(document["build"], BUILD)
        self.assertEqual(document["rows"], 2)
        row = document["items"][0]
        self.assertTrue(row["resolved"])
        self.assertEqual((row["name"], row["quality"], row["sell_price"]),
                         ("Worn Greatsword", 1, 20))
        self.assertEqual(row["icon_file_data_id"], 12345)

    def test_an_absent_id_is_resolved_false_inside_an_ok_document(self):
        code, document = self.document("--id", "999999999")
        self.assertEqual(code, 0)
        self.assertTrue(document["ok"], "a read table is not a refusal")
        rows = {row["id"]: row for row in document["items"]}
        self.assertTrue(rows[100]["resolved"])
        self.assertFalse(rows[999999999]["resolved"])

    def test_an_unreadable_table_refuses_by_name_and_exits_3(self):
        empty = Path(self.tmp.name) / "no-tables"
        empty.mkdir()
        code, document = self.document("--tables-root", str(empty))
        self.assertEqual(code, 3)
        self.assertFalse(document["ok"])
        self.assertEqual(document["refused"], "client_table_unavailable")
        self.assertIn("no client-table directory", document["detail"])


class CacheContract(unittest.TestCase):
    """`--cache-build` writes one file per build; the read path obeys its meta."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.build = fixture_root(self.root)
        self.argv = ["--document", "--id", "100", "--tables-root", str(self.root)]

    def run_main(self, argv):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = client_items.main(list(argv))
        return code, out.getvalue().strip(), err.getvalue().strip()

    def cache_file(self):
        return client_items.cache_path(self.build)

    def test_cache_build_writes_the_tables_and_the_source_sha(self):
        import hashlib
        summary = client_items.ClientCache.build(self.build)
        self.assertTrue(self.cache_file().is_file())
        self.assertEqual(summary["items"], 2)
        self.assertEqual(summary["icons"], 1)
        expected = hashlib.sha256((self.build / "ItemSparse.csv").read_bytes()).hexdigest()
        self.assertEqual(summary["sha256"], expected)
        cache = client_items.ClientCache.open(self.build)
        self.assertEqual(cache.meta["sha256"], expected)
        self.assertEqual(cache.meta["build"], BUILD)
        self.assertEqual(len(cache.resolver()), 2)
        record = cache.resolver().lookup(100)
        assert record is not None
        self.assertEqual(record["name"], "Worn Greatsword")

    def test_a_cached_document_is_byte_identical_to_the_parsed_one(self):
        client_items.ClientCache.build(self.build)
        cached = self.run_main(self.argv)[1]
        parsed = self.run_main(self.argv + ["--no-cache"])[1]
        self.assertEqual(cached, parsed)
        self.assertIn('"name": "Worn Greatsword"', cached)

    def test_deleting_the_cache_rebuilds_it_with_the_same_document(self):
        client_items.ClientCache.build(self.build)
        before = self.run_main(self.argv)[1]
        self.cache_file().unlink()
        code, after, err = self.run_main(self.argv)
        self.assertEqual(code, 0)
        self.assertEqual(after, before)
        self.assertEqual(err, "", "a missing cache is built, not complained about")
        self.assertTrue(self.cache_file().is_file(), "the read path rebuilt the cache")

    def test_a_changed_export_is_rejected_by_name_and_reparsed(self):
        client_items.ClientCache.build(self.build)
        write_csv(self.build / "ItemSparse.csv", SPARSE_HEADER, [
            [100, "Worn Greatsword Mk II", 1, 5, 17, 20, 104, 1, -1],
            [102, "Hearthstone", 1, 1, 0, 0, 0, 1, -1],
        ])
        code, document, err = self.run_main(self.argv)
        self.assertEqual(code, 0)
        self.assertIn("meta.sha256", err, "the rejection names the check that failed")
        self.assertIn("cache rejected", err)
        self.assertIn('"name": "Worn Greatsword Mk II"', document,
                      "the answer is the new export, never the stale cache")

    def test_no_cache_reads_the_export_and_writes_nothing(self):
        code, document, err = self.run_main(self.argv + ["--no-cache"])
        self.assertEqual(code, 0)
        self.assertIn('"name": "Worn Greatsword"', document)
        self.assertFalse(self.cache_file().exists())


class ImporterGear(unittest.TestCase):
    """The importer names a blank gear record, and labels what it cannot."""

    def resolver(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        fixture_root(self.tmp.name)
        return client_items.ItemResolver.load(tables_root=Path(self.tmp.name))

    def block(self, items):
        return {"character": {"name": "Test", "class": "Warrior", "level": 1,
                              "faction": "Alliance"},
                "equipment": items}

    def test_blank_name_resolves_from_the_client_table(self):
        resolver = self.resolver()
        captured = datetime.datetime(2026, 12, 3, tzinfo=datetime.timezone.utc)
        block = self.block([{"id": 100, "slot": "mainHand", "name": ""}])
        doc = sync.build_armory_doc("Test-1", block, "Test", "test", captured, resolver)
        self.assertEqual(doc["gear"]["weapon"]["name"], "Worn Greatsword")
        self.assertEqual(doc["gear"]["weapon"]["quality"], 1)
        self.assertEqual(doc["gear"]["weapon"]["itemLevel"], 5)

    def test_unanswered_id_is_labelled_in_json_and_report(self):
        resolver = self.resolver()
        captured = datetime.datetime(2026, 12, 3, tzinfo=datetime.timezone.utc)
        block = self.block([{"id": 999999999, "slot": "back", "name": ""}])
        doc = sync.build_armory_doc("Test-1", block, "Test", "test", captured, resolver)
        self.assertEqual(doc["gear"]["back"]["name"], "unresolved (client)")
        quest_doc = {"unresolved_ids": [], "log": [], "completed_count": 0, "resolved": 0}
        report = sync.build_state_report("Test-1", block, "Test", "test", quest_doc,
                                        captured, captured, resolver)
        self.assertIn("id 999999999 (unresolved (client))", report)

    def test_counts_say_who_named_the_gear(self):
        resolver = self.resolver()
        block = self.block([{"id": 100, "slot": "mainHand", "name": ""},
                            {"id": 102, "slot": "shirt", "name": "Hearthstone"},
                            {"id": 999999999, "slot": "back", "name": ""}])
        counts = sync.gear_resolution(block, resolver)
        self.assertEqual(counts, {"items": 3, "named_by_dump": 1,
                                  "named_by_client": 1, "unresolved": 1})

    def test_without_a_table_the_old_label_stands(self):
        captured = datetime.datetime(2026, 12, 3, tzinfo=datetime.timezone.utc)
        block = self.block([{"id": 100, "slot": "mainHand", "name": ""}])
        doc = sync.build_armory_doc("Test-1", block, "Test", "test", captured, None)
        self.assertEqual(doc["gear"]["weapon"]["name"], "id 100 (name unresolved)")


@unittest.skipUnless((client_items.TABLES_ROOT).is_dir(), "no client-table cache in this checkout")
class RealTable(unittest.TestCase):
    """The committed 1.60.1.71139 export, read by the real resolver."""

    @classmethod
    def setUpClass(cls):
        cls.resolver = client_items.ItemResolver.load()

    def test_the_seven_login_seed_ids_resolve(self):
        expected = {
            271669: ("Thendal Warrior's Shirt", 1, 1),
            263410: ("Watcher's Mail Chest", 1, 5),
            271672: ("Thendal Warrior's Pants", 0, 1),
            257257: ("Thendal Ranger's Shoes", 1, 5),
            264908: ("Ancient Heirloom", 1, 1),
            257277: ("Windblown Short Cloak", 1, 5),
            258882: ("Worn Greatsword", 1, 5),
        }
        for item_id, (name, quality, level) in expected.items():
            item = self.resolver.describe(item_id)
            self.assertTrue(item["resolved"], item_id)
            self.assertEqual((item["name"], item["quality"], item["item_level"]),
                             (name, quality, level))

    def test_an_absent_id_stays_unresolved(self):
        self.assertEqual(self.resolver.name(999999999), "unresolved (client)")

    def test_the_table_is_the_expected_size(self):
        self.assertEqual(len(self.resolver), 19377)

    def test_encrypted_chunks_are_counted_not_invented(self):
        # 15 ItemSparse chunks want TACT keys and read back zero-filled. The
        # source record counts them; no row from them is ever named.
        if not (self.resolver.build_dir / "source.json").is_file():
            self.skipTest("no source.json beside this build's tables")
        self.assertEqual(self.resolver.encrypted_rows, 89)
        self.assertTrue(self.resolver.encrypted_notes)


# A capture taken before the 0.26 rename; the filename is history, not a bug.
DUMP = Path.home() / ".hermes/attachments/HermesAddon-41.lua"


@unittest.skipUnless(DUMP.is_file(), "HermesAddon-41.lua not on this host")
class RealDump(unittest.TestCase):
    """The acceptance case: a real dump import names all seven gear ids."""

    def test_money_bananastand_gear_is_named(self):
        _, chars = sync.parse_dump(DUMP)
        key, block = next((k, b) for k, b in chars.items()
                          if k.startswith("Money-") and isinstance(b, dict))
        resolver = client_items.ItemResolver.load()
        captured = sync.capture_datetime(
            block, datetime.datetime.now(datetime.timezone.utc))
        doc = sync.build_armory_doc(key, block, "Money Bananastand",
                                    "money-bananastand", captured, resolver)
        names = {slot: item["name"] for slot, item in doc["gear"].items()}
        self.assertEqual(len(names), 7)
        self.assertEqual(names["shirt"], "Thendal Warrior's Shirt")
        self.assertEqual(names["weapon"], "Worn Greatsword")
        self.assertNotIn("unresolved (client)", names.values())


if __name__ == "__main__":
    unittest.main(verbosity=2)
