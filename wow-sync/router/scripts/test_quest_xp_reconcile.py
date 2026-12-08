#!/usr/bin/env python3
"""Tests for the quest XP reconciliation maths (see `recipes/client-data-mining.md`).

The rule under test: a turn-in's awarded XP is compared with the quest DB's base
reward, and only a gap wider than 5% is a finding. The game pays 1-3% above the
base at runtime, so anything inside that band is agreement, not drift.

Two real-data cases sit beside the unit cases: the corrected rows carry the value
that makes a runtime-awarded turn-in agree, and a real dump reconciles into the
three buckets without losing an observation.

Run: python3 wow-sync/router/scripts/test_quest_xp_reconcile.py
"""

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

# The importer is a script, not a package: load it by path so the test imports the
# module the run actually uses rather than a copy.
_spec = importlib.util.spec_from_file_location("wow_character_sync",
                                               SCRIPTS / "wow_character_sync.py")
assert _spec and _spec.loader, "the importer is not importable from this tree"
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)

QUESTS_JSON = SCRIPTS.parents[1] / "databases/polestar/data/forever/quests.json"
EXCEPTIONS_JSON = SCRIPTS.parents[1] / "databases/polestar/data/forever/quest-xp-exceptions.json"
# A capture taken before the 0.26 rename; the filename is history, not a bug.
REAL_DUMP = Path.home() / ".hermes/attachments/HermesAddon-41.lua"
CACHE_TAG = "client quest cache, build 1.60.1.71139"
# Below this the suite is silently testing nothing -- the failure mode a
# pytest-style file without a runner has. `__main__` refuses to pass on it.
MINIMUM_TESTS = 22


def turn_in(qid, xp, at=0):
    return {"kind": "questTurnedIn", "questID": qid, "xp": xp, "at": at}


def dump(*entries):
    return {"eventLog": {"entries": list(entries)}}


def quest_db(xp, qid=1, title="One"):
    return {str(qid): {"id": qid, "title": title, "xp": xp}}


def reconcile(block, db, key="Test-1", exceptions=None):
    # Unit cases file no exceptions, so the numbers they assert are the numbers
    # the comparison makes; a test that wants the file's exceptions asks for it.
    return sync.reconcile_quest_xp(key, block, db,
                                   exceptions={} if exceptions is None else exceptions)


class Threshold(unittest.TestCase):
    def test_threshold_is_the_documented_five_percent(self):
        self.assertEqual(sync.QUEST_XP_THRESHOLD_PCT, 5.0)

    def test_a_runtime_bonus_inside_the_band_is_not_a_mismatch(self):
        out = reconcile(dump(turn_in(1, 1030)), quest_db(1000))
        self.assertEqual(out["mismatches"], [])
        self.assertEqual(out["within_threshold"], 1)
        self.assertEqual(out["observations"], 1)

    def test_exactly_the_threshold_is_still_agreement(self):
        # `>`, not `>=`: a 5.0% gap is the edge of the runtime-bonus band.
        out = reconcile(dump(turn_in(1, 1050)), quest_db(1000))
        self.assertEqual(out["mismatches"], [])
        self.assertEqual(out["within_threshold"], 1)

    def test_a_gap_past_the_threshold_is_a_mismatch_with_its_delta(self):
        out = reconcile(dump(turn_in(1, 1051)), quest_db(1000))
        self.assertEqual(len(out["mismatches"]), 1)
        row = out["mismatches"][0]
        self.assertEqual(
            (row["id"], row["xp_awarded"], row["xp_db"], row["delta_pct"]),
            (1, 1051, 1000, 5.1))

    def test_an_award_below_the_base_is_flagged_too(self):
        # A turn-in that pays less than the base is just as wrong as one that
        # pays more, so the comparison is on the absolute gap.
        out = reconcile(dump(turn_in(6624, 3193)),
                        quest_db(3900, qid=6624, title="Triage"))
        self.assertEqual([m["id"] for m in out["mismatches"]], [6624])
        self.assertEqual(out["mismatches"][0]["delta_pct"], -18.1)


class Buckets(unittest.TestCase):
    def test_a_quest_the_db_does_not_price_is_unpriced_not_a_mismatch(self):
        out = reconcile(dump(turn_in(1, 900)),
                        {"1": {"id": 1, "title": "One", "xp": None}})
        self.assertEqual(out["mismatches"], [])
        self.assertEqual(out["unpriced"],
                         [{"id": 1, "xp_awarded": 900, "reason": "no xp in db"}])

    def test_an_id_absent_from_the_db_is_unpriced(self):
        out = reconcile(dump(turn_in(9999, 900)), quest_db(1000))
        self.assertEqual(out["mismatches"], [])
        self.assertEqual([u["reason"] for u in out["unpriced"]], ["id not in db"])

    def test_a_zero_award_says_nothing_about_the_base_reward(self):
        # Level cap or an already-paid repeatable: 0 paid says the base is not
        # proven wrong, so it is not reported as a -100% mismatch.
        out = reconcile(dump(turn_in(1, 0)), quest_db(4400))
        self.assertEqual(out["mismatches"], [])
        self.assertEqual([u["reason"] for u in out["unpriced"]],
                         ["turn-in paid no xp"])

    def test_every_observation_lands_in_exactly_one_bucket(self):
        block = dump(turn_in(1, 1000), turn_in(2, 5000), turn_in(3, 0),
                     turn_in(4, 900))
        db = {"1": {"title": "priced", "xp": 1000},
              "2": {"title": "wrong", "xp": 2000},
              "3": {"title": "no award", "xp": 4400},
              "4": {"title": "unpriced", "xp": None}}
        out = reconcile(block, db)
        self.assertEqual(out["observations"], 4)
        self.assertEqual(
            out["within_threshold"] + len(out["mismatches"])
            + len(out["accepted_exceptions"]) + len(out["unpriced"]),
            4)
        self.assertEqual([m["id"] for m in out["mismatches"]], [2])


class AcceptedDeltas(unittest.TestCase):
    """A filed exception silences exactly the delta it was filed for."""

    EXC = {6624: {"id": 6624, "xp_awarded": 3193, "xp_db": 3900,
                  "reason": "out-levelled award"}}
    TRIAGE = quest_db(3900, qid=6624, title="Triage")

    def test_a_filed_delta_is_accepted_not_mismatched(self):
        out = reconcile(dump(turn_in(6624, 3193)), self.TRIAGE, exceptions=self.EXC)
        self.assertEqual(out["mismatches"], [])
        self.assertEqual(len(out["accepted_exceptions"]), 1)
        row = out["accepted_exceptions"][0]
        self.assertEqual((row["id"], row["xp_awarded"], row["xp_db"],
                          row["delta_pct"], row["reason"]),
                         (6624, 3193, 3900, -18.1, "out-levelled award"))
        self.assertEqual(out["within_threshold"], 0)

    def test_the_exception_covers_only_the_award_it_was_filed_for(self):
        # A later build paying a different amount is news, not a covered delta.
        out = reconcile(dump(turn_in(6624, 3300)), self.TRIAGE, exceptions=self.EXC)
        self.assertEqual(out["accepted_exceptions"], [])
        self.assertEqual([m["id"] for m in out["mismatches"]], [6624])

    def test_the_exception_lapses_when_the_row_moves(self):
        # Re-priced row: the filed pair no longer matches, so the gap resurfaces.
        out = reconcile(dump(turn_in(6624, 3193)), quest_db(2500, qid=6624),
                        exceptions=self.EXC)
        self.assertEqual(out["accepted_exceptions"], [])
        self.assertEqual([m["id"] for m in out["mismatches"]], [6624])

    def test_an_exception_does_not_cover_another_quest(self):
        out = reconcile(dump(turn_in(7, 500)), quest_db(1000, qid=7),
                        exceptions=self.EXC)
        self.assertEqual([m["id"] for m in out["mismatches"]], [7])

    def test_a_malformed_exception_file_raises_instead_of_silently_emptying(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with self.subTest("missing file is simply no exceptions"):
                self.assertEqual(
                    sync.load_quest_xp_exceptions(Path(tmp) / "absent.json"), {})
            path = Path(tmp) / "bad.json"
            path.write_text('{"exception": []}', encoding="utf-8")
            with self.assertRaises(ValueError):
                sync.load_quest_xp_exceptions(path)
            path.write_text('{"exceptions": [{"id": "6624"}]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                sync.load_quest_xp_exceptions(path)
            path.write_text('{"exceptions": [{"id": 6624, "xp_awarded": 3193,'
                            ' "xp_db": 3900, "reason": "why"}]}', encoding="utf-8")
            self.assertEqual(list(sync.load_quest_xp_exceptions(path)), [6624])

    @unittest.skipUnless(EXCEPTIONS_JSON.is_file(), "no exceptions file in this tree")
    def test_the_triage_delta_is_filed_with_its_reason_and_witnesses(self):
        filed = sync.load_quest_xp_exceptions(EXCEPTIONS_JSON)
        self.assertIn(6624, filed)
        row = filed[6624]
        self.assertEqual((row["xp_awarded"], row["xp_db"]), (3193, 3900))
        self.assertIn(row["build"], ("1.60.1.71139",))
        self.assertGreater(len((row.get("reason") or "").strip()), 80)
        witnesses = row.get("witnesses_checked") or []
        self.assertGreaterEqual(len(witnesses), 3)
        for witness in witnesses:
            self.assertTrue(witness.get("witness") and witness.get("result"),
                            witness)


class Observations(unittest.TestCase):
    def test_one_row_per_quest_reports_the_latest_award(self):
        out = reconcile(dump(turn_in(1, 900, at=10), turn_in(1, 1200, at=20)),
                        quest_db(1000))
        self.assertEqual(out["observations"], 1)
        self.assertEqual(len(out["mismatches"]), 1)
        self.assertEqual(out["mismatches"][0]["xp_awarded"], 1200)
        self.assertEqual(out["mismatches"][0]["observations"], 2)

    def test_one_quest_rewarded_differently_twice_names_both_awards(self):
        out = reconcile(dump(turn_in(1, 500, at=10), turn_in(1, 1500, at=20)),
                        quest_db(1000))
        self.assertEqual(out["mismatches"][0]["variants"], [500, 1500])
        self.assertEqual(out["mismatches"][0]["xp_awarded"], 1500)

    def test_malformed_turn_ins_are_counted_not_coerced(self):
        block = dump(
            turn_in("1", 1000),                        # questID not an integer
            turn_in(2, None),                          # xp missing
            turn_in(3, True),                          # xp is a boolean
            {"kind": "questAccepted", "questID": 4},   # a different event kind
            {"kind": "money", "copper": 12},
            turn_in(5, 1000),                          # the one usable row
        )
        rows, dropped = sync.quest_xp_observations(block)
        self.assertEqual(dropped, 3)
        self.assertEqual([r["id"] for r in rows], [5])

    def test_a_character_without_an_event_log_has_nothing_to_compare(self):
        for block in ({}, {"eventLog": None}, {"eventLog": {"entries": []}},
                      {"eventLog": {"entries": "not a list"}}):
            out = reconcile(block, quest_db(1000))
            self.assertEqual(out["observations"], 0)
            self.assertEqual(out["mismatches"], [])


@unittest.skipUnless(QUESTS_JSON.is_file(), "quests.json not in this tree")
class CorrectedRows(unittest.TestCase):
    """The three client-cache corrections, proven by the effect they have.

    A row is only worth correcting if a turn-in at the cache's award lands inside
    the runtime-bonus band. Pinning the number alone would not show that, and
    would not catch a later refresh putting the Questie value back.
    """

    CORRECTIONS = ((4126, 14800, 5650), (4241, 11450, 5450), (4136, 5550, 2650))

    def setUp(self):
        import json
        with QUESTS_JSON.open(encoding="utf-8") as fh:
            self.db = json.load(fh)

    def test_corrected_rows_carry_the_cache_value_and_its_provenance(self):
        for qid, cache_xp, _ in self.CORRECTIONS:
            with self.subTest(qid=qid):
                row = self.db[str(qid)]
                self.assertEqual(row["xp"], cache_xp)
                self.assertIn(CACHE_TAG, row["source"])

    def test_a_runtime_award_agrees_only_with_the_corrected_value(self):
        for qid, cache_xp, stale_xp in self.CORRECTIONS:
            with self.subTest(qid=qid):
                # 2% above the base: what the game actually pays for a turn-in.
                awarded = round(cache_xp * 1.02)
                corrected = reconcile(dump(turn_in(qid, awarded)), self.db)
                self.assertEqual(corrected["within_threshold"], 1,
                                 f"{qid}: {awarded} vs corrected {cache_xp}")
                self.assertEqual(corrected["mismatches"], [])
                stale = reconcile(dump(turn_in(qid, awarded)),
                                  {str(qid): {"title": "stale", "xp": stale_xp}})
                self.assertEqual([m["id"] for m in stale["mismatches"]], [qid],
                                 f"{qid}: the old value should not agree")


@unittest.skipUnless(REAL_DUMP.is_file(), "HermesAddon-41.lua not on this host")
class RealDump(unittest.TestCase):
    """The acceptance case: a real dump reconciles against the real quest DB."""

    def test_real_dump_reconciles_without_losing_an_observation(self):
        import json
        raw, chars = sync.parse_dump(REAL_DUMP)
        with QUESTS_JSON.open(encoding="utf-8") as fh:
            db = json.load(fh)
        reported = 0
        for key, block in chars.items():
            if not isinstance(block, dict):
                continue
            out = reconcile(block, db, key=key)
            reported += out["observations"]
            self.assertEqual(out["dropped"], 0, key)
            self.assertEqual(
                out["within_threshold"] + len(out["mismatches"])
                + len(out["accepted_exceptions"]) + len(out["unpriced"]),
                out["observations"], key)
            for row in out["mismatches"]:
                self.assertGreater(abs(row["delta_pct"]),
                                   sync.QUEST_XP_THRESHOLD_PCT, row)
        self.assertGreater(reported, 0, "no turn-ins found in the real dump")

    @unittest.skipUnless(EXCEPTIONS_JSON.is_file(), "no exceptions file in this tree")
    def test_the_filed_exception_clears_the_real_dump(self):
        # The acceptance case for t_78b06a18: with the file in place, the same
        # dump that flagged 6624 reports it as accepted and flags nothing else.
        import json
        _, chars = sync.parse_dump(REAL_DUMP)
        with QUESTS_JSON.open(encoding="utf-8") as fh:
            db = json.load(fh)
        filed = sync.load_quest_xp_exceptions(EXCEPTIONS_JSON)
        mismatches, accepted, observed = [], [], 0
        for key, block in chars.items():
            if not isinstance(block, dict):
                continue
            out = sync.reconcile_quest_xp(key, block, db, exceptions=filed)
            observed += out["observations"]
            mismatches += out["mismatches"]
            accepted += out["accepted_exceptions"]
        self.assertGreater(observed, 0)
        self.assertEqual(mismatches, [], "the exception must leave nothing unexplained")
        self.assertEqual([a["id"] for a in accepted], [6624])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    discovered = suite.countTestCases()
    if discovered < MINIMUM_TESTS:
        print(f"FAIL: only {discovered} test(s) discovered, expected at least "
              f"{MINIMUM_TESTS} -- a green run would prove nothing")
        sys.exit(1)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
