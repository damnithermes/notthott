"""Adversarial suite for the addon's lean export.

Feeds Export.lua snapshots the client never produces — nil sections, wrong types,
hostile quest ids, unicode and control characters, empty guilds — and asserts the
writer neither throws nor silently drops the section. Runs under lua5.1, the same
runtime the game uses for this file.

    python3 torture_export.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))

from wowlab import codec, dumpio  # noqa: E402

EXPORT_LUA = (LAB.parent.parent / "wow-character" / "router" / "hermes-addon"
              / "HermesAddon" / "Export.lua")

DRIVER = '''
local exportPath, srcPath, outPath = ...
dofile(exportPath)
local Export = assert(_G.HermesExport, "Export.lua did not load standalone")
local input = assert(loadfile(srcPath))
local ok, snapshot = pcall(input)
if not ok then error("snapshot did not load: " .. tostring(snapshot)) end
local key = snapshot.key or "Test-6796"
snapshot.key = nil
local okBuild, payload = pcall(Export.build, { [key] = snapshot })
if not okBuild then error("build threw: " .. tostring(payload)) end
local file = assert(io.open(outPath, "w"))
file:write("HermesAddonDB = " .. Export.toLua(payload))
file:close()
'''

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


LUATYPE = {str: "string", int: "number", float: "number", bool: "boolean", dict: "table",
           list: "table", type(None): "nil"}


def lua(value, indent=0) -> str:
    """Python value -> Lua literal (tests write their snapshots as Lua)."""
    pad = "  " * indent
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        if not value:
            return "{}"
        return "{\n" + ",\n".join(pad + "  " + lua(v, indent + 1) for v in value) + "\n" + pad + "}"
    if isinstance(value, dict):
        if not value:
            return "{}"
        parts = [f'{pad}  ["{k}"] = {lua(v, indent + 1)}' for k, v in value.items()]
        return "{\n" + ",\n".join(parts) + "\n" + pad + "}"
    raise TypeError(type(value))


def run(snapshot: dict, tmp: Path, key: str = "Test-6796") -> dict:
    snapshot = dict(snapshot)
    snapshot["key"] = key
    src = tmp / "snapshot.lua"
    src.write_text("return " + lua(snapshot) + "\n", encoding="utf-8")
    out = tmp / "export.lua"
    driver = tmp / "driver.lua"
    driver.write_text(DRIVER, encoding="utf-8")
    result = subprocess.run(["lua5.1", str(driver), str(EXPORT_LUA), str(src), str(out)],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    # Export.build() emits { schema = 3, characters = { key = lean } }, which is
    # exactly the shape parse_dump calls the character map.
    return dumpio.parse_dump(out)[1]


def base(**overrides) -> dict:
    snapshot = {"addonVersion": "0.23.0", "dumpedAt": 1796243552,
                "character": {"name": "Tester", "nameFull": "Tester Testerson", "level": 10,
                              "clientBuild": "71139", "realmId": "6796"}}
    snapshot.update(overrides)
    return snapshot


class Assert:
    def __init__(self):
        self.failures = []

    def equal(self, got, want, message):
        if got != want:
            self.failures.append(f"{message}: got {got!r}, want {want!r}")

    def true(self, value, message):
        if not value:
            self.failures.append(f"{message}: got {value!r}")


@case
def empty_snapshot_builds(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    chars = run({}, tmp)
    block = chars.get("Test-6796") or {}
    assert_.equal(block.get("questsCompleted"), "", "no quests encodes to empty string")
    assert_.equal(block.get("schema"), 3, "schema written on the block")
    assert_.equal(block.get("equipment"), {}, "missing equipment becomes an empty table")


@case
def character_block_missing(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    db = run({"dumpedAt": 1}, tmp)
    block = (db or {}).get("Test-6796") or {}
    assert_.equal(block.get("character"), {}, "no character table does not throw")


@case
def hostile_quest_ids(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    db = run(base(completedQuests=[5, 5, "6", 7.5, -3, 0, 8, True, 1e12]), tmp)
    blob = (db or {}).get("Test-6796", {}).get("questsCompleted") or ""
    ids = codec.decode(blob)
    # 5 duplicated collapses, "6" is a string, 7.5 and negatives and 0 are not ids,
    # true is a boolean; 8 and 1e12 are integer-valued numbers and survive.
    assert_.equal(ids, [5, 8, 1000000000000], f"only integer-valued positive ids survive: {ids}")
    assert_.true(ids == sorted(ids), "decoded ids are sorted")


@case
def codec_matches_python_for_real_dumps(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    for path in sorted(dumpio.dumps())[-4:]:
        db, chars = dumpio.parse_dump(path)
        for key, block in chars.items():
            out = run(block, tmp, key)
            blob = (out or {}).get(key, {}).get("questsCompleted") or ""
            expected, _ = dumpio.wsync.quest_ids_from_block(block)
            assert_.equal(codec.decode(blob), sorted({int(q) for q in expected}),
                          f"{path.name} {key}: Lua codec matches Python")


@case
def sections_wrong_type_do_not_throw(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    db = run(base(equipment="nope", bags=42, quests={"_x": 1}, talents="bad",
                  guild={"inGuild": True, "members": "x"},
                  reputation=7, professions=False, actionBars={}, auras=".", currencies=0,
                  macros="m", friends="f", loot="l", stats="s"), tmp)
    block = (db or {}).get("Test-6796") or {}
    for section in ("equipment", "bags", "questsOpen", "actionBars", "auras", "currencies", "macros"):
        assert_.equal(block.get(section), {}, f"{section} degraded to an empty table")


@case
def guild_in_guild_without_members(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    db = run(base(guild={"inGuild": True, "name": "Chosen"}), tmp)
    guild = ((db or {}).get("Test-6796") or {}).get("guild") or {}
    assert_.equal(guild.get("name"), "Chosen", "guild survives")
    assert_.equal(guild.get("members"), {}, "missing members becomes empty")


@case
def hostile_strings_round_trip(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    nasty = 'Quote " backslash \\ newline \n tab \t unicode élan 名字'
    db = run(base(character={"name": nasty, "nameFull": nasty, "level": 1},
                  macros=[{"scope": "character", "name": nasty, "body": nasty}]), tmp)
    block = (db or {}).get("Test-6796") or {}
    assert_.equal(block.get("character", {}).get("name"), nasty, "name survives escaping")
    assert_.equal((block.get("macros") or [{}])[0].get("body"), nasty, "macro body survives")


@case
def serializer_is_deterministic(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    snapshot = base(completedQuests=[3, 1, 2], stats={"b": 2, "a": 1}, auras=[{"id": 2}, {"id": 1}])
    first = lua(run(snapshot, tmp))
    second = lua(run(snapshot, tmp))
    assert_.equal(first, second, "same snapshot serialises identically")


@case
def scale_export(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    quests = list(range(1, 5001))
    db = run(base(completedQuests=quests), tmp)
    blob = (db or {}).get("Test-6796", {}).get("questsCompleted") or ""
    assert_.equal(codec.decode(blob), quests, "5000 ids round-trip")
    assert_.true(len(blob) <= 7000, f"5000 sequential ids stay under 7 KB: {len(blob)} B (base64 is 4/3)")


@case
def passthrough_sections_survive(assert_):
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    snapshot = base(pet={"exists": False}, equipmentSets={}, auctions={"bids": {}, "bidsAt": 1},
                    xpGains={"total": 0, "barXp": 0, "kills": {"count": 0, "xp": 0}})
    db = run(snapshot, tmp)
    block = (db or {}).get("Test-6796") or {}
    assert_.equal((block.get("pet") or {}).get("exists"), False, "pet passthrough")
    assert_.equal(block.get("auctions"), None, "auctions is never exported (market data)")
    assert_.equal((block.get("xpGains") or {}).get("total"), 0, "xpGains passthrough")


@case
def remember_is_guarded(assert_):
    """Export.remember must never be able to break a dump."""
    tmp = Path(tempfile.mkdtemp(dir=LAB / "out"))
    guard = '''
    dofile(...)
    local Export = assert(_G.HermesExport)
    HermesAddonDB = {}
    local ok = pcall(Export.remember, "Key-1", nil)
    local ok2 = pcall(Export.remember, nil, {})
    local ok3 = pcall(Export.remember, "Key-2", { character = "not a table" })
    io.write(tostring(ok) .. "," .. tostring(ok2) .. "," .. tostring(ok3))
    '''
    script = tmp / "guard.lua"
    script.write_text(guard, encoding="utf-8")
    result = subprocess.run(["lua5.1", str(script), str(EXPORT_LUA)], capture_output=True, text=True)
    assert_.equal(result.returncode, 0, f"no error: {result.stderr[:200]}")
    assert_.equal(result.stdout, "true,true,true", "bad arguments are absorbed, not raised")


def main() -> int:
    (LAB / "out").mkdir(parents=True, exist_ok=True)
    passed = failed = 0
    for fn in CASES:
        assert_ = Assert()
        try:
            fn(assert_)
        except Exception as exc:  # noqa: BLE001 - a raising case is a failing case
            assert_.failures.append(f"raised: {exc}")
        ok = not assert_.failures
        passed += ok
        failed += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {fn.__name__}")
        for failure in assert_.failures:
            print("        " + failure[:400])
    print(f"\n{passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())