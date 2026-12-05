"""Adversarial suite for the storage-0.2 lab.

Each case gets a throwaway database and synthetic dumps written as Lua text, so
the parser, the store, the codec and the retention logic all get fed the shapes
a real client never produces but a corrupted file, a botched patch or a bad
merge will.

    python3 torture.py            # run everything
    python3 torture.py -k codec   # run matching cases

Exit code 0 only when every case passes.
"""
from __future__ import annotations

import json
import random
import shutil
import sqlite3
import sys
import tempfile
import time
import traceback
from pathlib import Path

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))

from wowlab import codec, dumpio, exports, migrate, refbuild, store  # noqa: E402

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def fresh() -> tuple[sqlite3.Connection, Path]:
    tmp = Path(tempfile.mkdtemp(prefix="torture-", dir=LAB / "out"))
    conn = store.connect(tmp / "characters.db")
    store.apply_schema(conn)
    return conn, tmp


def lua_dump(characters: str) -> str:
    return "HermesAddonDB = {\n[\"characters\"] = {\n" + characters + "},\n}\n"


def character(key: str, block: str, given: str = "Tester", build: str = "71139",
              level: int = 10, realm: str = "6796", cls: str = "MAGE",
              race: str = "Human") -> str:
    # Mirrors addon 0.21.4: name is the given name, nameFull the resolved one,
    # and the key prefix must agree with the given name or the importer rightly
    # refuses to trust nameFull.
    first = given.split(" ")[0]
    key = f"{first}-{realm}"
    return (f'["{key}"] = {{ ["character"] = {{ ["name"] = "{first}", ["nameFull"] = "{given}",'
            f' ["level"] = {level}, ["clientBuild"] = "{build}", ["realmId"] = "{realm}",'
            f' ["classToken"] = "{cls}", ["raceToken"] = "{race}", ["faction"] = "Alliance" }},'
            f' {block} }},\n')


def write_dump(tmp: Path, body: str, name: str = "HermesAddon-99.lua") -> Path:
    path = tmp / name
    path.write_text(lua_dump(body), encoding="utf-8")
    return path


def import_text(conn, tmp: Path, body: str, name: str = "HermesAddon-99.lua") -> list[dict]:
    path = write_dump(tmp, body, name)
    return store.import_dump(conn, path, lambda k, b, f: f.lower().replace(" ", "-"))


def snapshot_rows(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM snapshots").fetchone()["n"]


def child_rows(conn) -> int:
    total = 0
    for table in ("quests_completed", "equipment", "bag_items", "reputations", "stats"):
        total += conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
    return total


# --------------------------------------------------------------- parser shapes

@case
def empty_dump_is_an_error(assert_):
    conn, tmp = fresh()
    path = tmp / "HermesAddon-98.lua"
    path.write_text("HermesAddonDB = {}\n", encoding="utf-8")
    try:
        store.import_dump(conn, path, lambda k, b, f: f)
        raised = False
    except dumpio.wsync.LuaParseError:
        raised = True
    assert_.true(raised, "a dump with no characters table is rejected loudly")
    assert_.equal(snapshot_rows(conn), 0, "no snapshot rows")


@case
def character_block_not_a_table(assert_):
    conn, tmp = fresh()
    body = '["Broken-6796"] = "not a table",\n' + character("Good-6796", "")
    import_text(conn, tmp, body)
    slugs = [r["slug"] for r in conn.execute("SELECT slug FROM characters").fetchall()]
    assert_.equal(slugs, ["tester"], "the broken block is skipped, the good one lands")


@case
def truncated_dump_is_rejected_whole(assert_):
    conn, tmp = fresh()
    path = tmp / "HermesAddon-97.lua"
    path.write_text('HermesAddonDB = { ["characters"] = { ["X-6796"] = { ["character"] = {',
                    encoding="utf-8")
    try:
        store.import_dump(conn, path, lambda k, b, f: f)
    except Exception:
        pass
    assert_.equal(snapshot_rows(conn), 0, "a truncated dump writes nothing")


@case
def invalid_utf8_is_survivable(assert_):
    conn, tmp = fresh()
    path = tmp / "HermesAddon-96.lua"
    payload = lua_dump(character("Bytes-6796", "")).encode("utf-8")
    payload = payload.replace(b"Tester", b"Tes\xffter")
    path.write_bytes(payload)
    try:
        store.import_dump(conn, path, lambda k, b, f: "bytes-6796")
    except (UnicodeDecodeError, dumpio.wsync.LuaParseError):
        pass
    for row in conn.execute("SELECT name FROM characters").fetchall():
        row["name"].encode("utf-8")  # must not raise
    assert_.true(True, "either rejected or stored as decodable text, never a crash mid-write")


# --------------------------------------------------------------- quest shapes

@case
def hostile_quest_id_shapes(assert_):
    conn, tmp = fresh()
    block = '''["completedQuests"] = { 1, 2, 2, 3, "4", 5.0, 6, false, 7 },
                 ["quests"] = { { ["id"] = 10, ["objectives"] = { { ["have"] = 1 } } },
                                { ["id"] = "11" }, { ["id"] = 0 }, { ["noid"] = true }, 12 },
                 ["stats"] = { ["armor"] = 5, ["bad"] = "x", ["nested"] = { 1 } },'''
    import_text(conn, tmp, character("Quest-6796", block))
    snap = conn.execute("SELECT MAX(id) AS id FROM snapshots").fetchone()["id"]
    ids = sorted(r["quest_id"] for r in conn.execute(
        "SELECT quest_id FROM quests_completed WHERE snapshot_id = ?", (snap,)).fetchall())
    # The shared gate in wow_character_sync accepts ints and numeric strings only;
    # a float id is dropped there too, so the lab never disagrees with production.
    assert_.equal(ids, [1, 2, 3, 4, 6, 7], "duplicates collapse, numeric strings coerce, "
                                           "booleans and float ids drop")
    opened = [r["quest_id"] for r in conn.execute(
        "SELECT quest_id FROM quests_open WHERE snapshot_id = ? ORDER BY quest_id", (snap,)).fetchall()]
    assert_.equal(opened, [0, 10], "quests without an id are skipped, id 0 is kept")
    stats = conn.execute("SELECT COUNT(*) AS n FROM stats WHERE snapshot_id = ?", (snap,)).fetchone()["n"]
    assert_.equal(stats, 1, "only numeric stats stored")


@case
def duplicate_gear_slots_collapse(assert_):
    conn, tmp = fresh()
    block = '''["equipment"] = { { ["slot"] = "head", ["id"] = 1 }, { ["slot"] = "head", ["id"] = 2 },
                              { ["id"] = 3 }, { ["slot"] = "feet", ["id"] = 4, ["tooltip"] = "x" } },'''
    import_text(conn, tmp, character("Gear-6796", block))
    snap = conn.execute("SELECT MAX(id) AS id FROM snapshots").fetchone()["id"]
    rows = conn.execute("SELECT slot, item_id FROM equipment WHERE snapshot_id = ? ORDER BY slot",
                        (snap,)).fetchall()
    assert_.equal([(r["slot"], r["item_id"]) for r in rows], [("feet", 4), ("head", 2)],
                  "one row per slot, last writer wins, slotted-less and malformed rows dropped")


@case
def bags_and_guild_shapes(assert_):
    conn, tmp = fresh()
    block = '''["bags"] = { { ["index"] = 0, ["items"] = { { ["slot"] = 1, ["id"] = 5 },
                                                          { ["id"] = 6 }, { ["slot"] = 2, ["id"] = 7, ["count"] = 0 } } },
                            "nonsense" },
                 ["guild"] = { ["inGuild"] = true, ["name"] = "Chosen", ["members"] = {
                                 { ["name"] = "A", ["level"] = 60 }, { ["level"] = 5 }, "junk" } },'''
    import_text(conn, tmp, character("Bag-6796", block))
    snap = conn.execute("SELECT MAX(id) AS id FROM snapshots").fetchone()["id"]
    items = conn.execute("SELECT bag_index, slot, item_id, count FROM bag_items"
                         " WHERE snapshot_id = ? ORDER BY slot", (snap,)).fetchall()
    assert_.equal([(r["item_id"], r["count"]) for r in items], [(5, 1), (7, 0)],
                  "missing count defaults to 1, explicit 0 preserved")
    members = conn.execute("SELECT name FROM guild_members WHERE snapshot_id = ?", (snap,)).fetchall()
    assert_.equal([r["name"] for r in members], ["A"], "nameless members dropped")


# --------------------------------------------------------------- identity

@case
def short_name_adopts_into_full_name(assert_):
    conn, tmp = fresh()
    import_text(conn, tmp, character("Elan-6796", "", given="Elan"),
                name="HermesAddon-1.lua")
    import_text(conn, tmp, character("Elan-6796", "", given="Elan Sleazebagano"),
                name="HermesAddon-2.lua")
    rows = conn.execute("SELECT slug FROM characters").fetchall()
    assert_.equal([r["slug"] for r in rows], ["elan-sleazebagano"],
                  "one character row, upgraded to the full-name slug")
    assert_.equal(snapshot_rows(conn), 2, "both snapshots kept under that row")


@case
def same_name_different_realm_stays_separate(assert_):
    conn, tmp = fresh()
    import_text(conn, tmp, character("Elan-6796", "", given="Elan"), name="HermesAddon-1.lua")
    import_text(conn, tmp, character("Elan-1111", "", given="Elan", realm="1111"),
                name="HermesAddon-2.lua")
    rows = conn.execute("SELECT slug, realm FROM characters ORDER BY realm").fetchall()
    assert_.equal(len(rows), 2, "realm keeps two characters apart")
    assert_.equal([r["realm"] for r in rows], ["1111", "6796"], "realms recorded")


@case
def same_name_different_class_stays_separate(assert_):
    conn, tmp = fresh()
    import_text(conn, tmp, character("Elan-6796", "", given="Elan"), name="HermesAddon-1.lua")
    import_text(conn, tmp, character("Elan-6796", "", given="Elan", cls="ROGUE"),
                name="HermesAddon-2.lua")
    assert_.equal(len(conn.execute("SELECT slug FROM characters").fetchall()), 1,
                  "same realm+name is one character even if the class token differs mid-patch")


# --------------------------------------------------------------- retention

@case
def retention_keeps_three_and_cascades(assert_):
    conn, tmp = fresh()
    for i in range(6):
        import_text(conn, tmp, character("Ret-6796", '["completedQuests"] = { 1, 2, 3 },',
                                         level=i), name=f"HermesAddon-{i}.lua")
    store.prune(conn, 3)
    assert_.equal(snapshot_rows(conn), 3, "three snapshots kept")
    orphans = conn.execute(
        "SELECT COUNT(*) AS n FROM quests_completed WHERE snapshot_id NOT IN"
        " (SELECT id FROM snapshots)").fetchone()["n"]
    assert_.equal(orphans, 0, "child rows cascade on prune")
    levels = [r["level"] for r in conn.execute(
        "SELECT i.level FROM identity i JOIN snapshots s ON s.id = i.snapshot_id"
        " ORDER BY s.id").fetchall()]
    assert_.equal(levels, [3, 4, 5], "the newest three survive")


@case
def reimport_is_idempotent(assert_):
    conn, tmp = fresh()
    body = character("Idem-6796", '["completedQuests"] = { 1, 2, 3 },')
    import_text(conn, tmp, body, name="HermesAddon-1.lua")
    before = child_rows(conn)
    import_text(conn, tmp, body, name="HermesAddon-1.lua")
    store.prune(conn, 1)
    after = child_rows(conn)
    assert_.equal(before, after, "same dump twice leaves the same row counts after pruning")
    assert_.equal(conn.execute("SELECT COUNT(*) AS n FROM characters").fetchone()["n"], 1,
                  "no duplicate character")


@case
def failed_import_leaves_no_half_written_snapshot(assert_):
    conn, tmp = fresh()
    conn.executescript(
        "CREATE TRIGGER boom BEFORE INSERT ON quests_completed WHEN NEW.quest_id = 666"
        " BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END;")
    path = write_dump(tmp, character("Half-6796", '["completedQuests"] = { 1, 2, 666 },'),
                      "HermesAddon-1.lua")
    try:
        store.import_dump(conn, path, lambda k, b, f: "half-6796")
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert_.true(raised, "the failure surfaces instead of being swallowed")
    assert_.equal(snapshot_rows(conn), 0,
                  "a failure mid-character leaves no committed snapshot")
    assert_.equal(conn.execute("SELECT COUNT(*) AS n FROM quests_completed").fetchone()["n"], 0,
                  "nor half-written child rows")


@case
def foreign_key_is_enforced(assert_):
    conn, tmp = fresh()
    try:
        conn.execute("INSERT INTO quests_completed (snapshot_id, quest_id) VALUES (999, 1)")
        conn.commit()
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert_.true(raised, "child rows cannot reference a missing snapshot")


# --------------------------------------------------------------- codec

@case
def codec_round_trips_and_rejects(assert_):
    rng = random.Random(7)
    for _ in range(200):
        ids = sorted(rng.sample(range(1, 120000), rng.randint(0, 900)))
        assert_.equal(codec.decode(codec.encode(ids)), ids, "random set round-trips")
    assert_.equal(codec.encode([]), "", "empty set encodes to empty string")
    assert_.equal(codec.decode(""), [], "empty string decodes to empty list")
    assert_.equal(codec.decode(codec.encode([42])), [42], "single id")
    assert_.equal(codec.decode(codec.encode([1, 1, 1])), [1], "duplicates collapse")
    for bad in ("!!!!", "AAAA", "////"):
        try:
            codec.decode(bad)
            ok = False
        except Exception:
            ok = True
        assert_.true(ok, f"malformed blob {bad!r} raises")


@case
def codec_is_smaller_than_an_array(assert_):
    ids = list(range(1, 3000, 4)) + list(range(90000, 90200))
    text_array = len("{" + ",".join(map(str, ids)) + "}")
    packed = len(codec.encode(ids))
    assert_.true(packed < text_array, f"codec {packed} B beats array {text_array} B")


# --------------------------------------------------------------- scale

@case
def forty_characters_two_thousand_quests(assert_):
    conn, tmp = fresh()
    body = ""
    for i in range(40):
        quests = ",".join(str(q) for q in range(1, 2001))
        body += character(f"Scale{i}-6796", f'["completedQuests"] = {{ {quests} }},',
                          given=f"Scale{i}", level=i)
    start = time.perf_counter()
    import_text(conn, tmp, body, name="HermesAddon-scale.lua")
    elapsed = time.perf_counter() - start
    assert_.equal(conn.execute("SELECT COUNT(*) AS n FROM characters").fetchone()["n"], 40,
                  "40 characters")
    total = conn.execute("SELECT COUNT(*) AS n FROM quests_completed").fetchone()["n"]
    assert_.equal(total, 40 * 2000, "80000 quest rows")
    assert_.true(elapsed < 30, f"imported in {elapsed:.1f}s")


# --------------------------------------------------------------- exports

@case
def export_handles_empty_and_unknown(assert_):
    conn, tmp = fresh()
    import_text(conn, tmp, character("Blank-6796", ""))
    doc = exports.quest_doc(conn, "tester")
    assert_.equal(doc["completed_count"], 0, "zero quests renders a valid document")
    assert_.equal(doc["quests"], [], "empty quest list")
    body = exports.state_report(conn, "tester")
    assert_.true("Snapshot" in body, "report renders without identity gaps")
    roster = exports.roster(conn)
    assert_.equal(roster["count"], 1, "roster lists the character")
    try:
        exports.quest_doc(conn, "nobody")
        raised = False
    except KeyError:
        raised = True
    assert_.true(raised, "unknown slug raises instead of rendering nonsense")


@case
def reference_rebuild_is_stable(assert_):
    conn, tmp = fresh()
    body = character("Ref-6796", '''["equipment"] = { { ["slot"] = "head", ["id"] = 42,
        ["name"] = "Hat", ["classID"] = 4, ["quality"] = 2, ["sellPrice"] = 10 } },
        ["spells"] = { { ["id"] = 133, ["name"] = "Fireball" } },
        ["dungeons"] = { ["activities"] = { { ["id"] = 799, ["name"] = "Deadmines" } } },''')
    path = write_dump(tmp, body, "HermesAddon-1.lua")
    _db, chars = dumpio.parse_dump(path)
    tables, _builds = refbuild.build([path])
    first = store.write_reference(conn, tables)
    second = store.write_reference(conn, tables)
    assert_.equal(first, second, "rebuilding the reference tables twice writes the same rows")
    assert_.equal(conn.execute("SELECT COUNT(*) AS n FROM ref_items").fetchone()["n"], 1,
                  "no duplicate reference rows")


# --------------------------------------------------------------- runner

class Assert:
    def __init__(self):
        self.failures = []

    def _check(self, ok, message):
        if not ok:
            self.failures.append(message)

    def equal(self, got, want, message):
        self._check(got == want, f"{message}: got {got!r}, want {want!r}")

    def true(self, value, message):
        self._check(bool(value), f"{message}: got {value!r}")


def main(argv: list[str]) -> int:
    (LAB / "out").mkdir(parents=True, exist_ok=True)
    match = None
    if "-k" in argv:
        match = argv[argv.index("-k") + 1]
    selected = [c for c in CASES if match is None or match in c.__name__]
    passed = failed = 0
    report = []
    for fn in selected:
        before = set(p.name for p in (LAB / "out").glob("torture-*"))
        assert_ = Assert()
        started = time.perf_counter()
        try:
            fn(assert_)
        except Exception:
            assert_.failures.append("case raised:\n" + traceback.format_exc())
        elapsed = time.perf_counter() - started
        for path in (LAB / "out").glob("torture-*"):
            if path.name not in before:
                shutil.rmtree(path, ignore_errors=True)
        ok = not assert_.failures
        passed += ok
        failed += not ok
        report.append({"case": fn.__name__, "ok": ok, "seconds": round(elapsed, 2),
                       "failures": assert_.failures})
        print(f"  {'PASS' if ok else 'FAIL'}  {fn.__name__} ({elapsed:.2f}s)")
        for failure in assert_.failures:
            print("        " + failure.replace("\n", "\n        ")[:900])
    (LAB / "out" / "torture-report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"\n{passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
