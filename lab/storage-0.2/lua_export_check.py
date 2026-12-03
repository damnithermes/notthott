"""Offline proof that the addon's lean export matches the full dump.

Runs the addon's own Export.lua under lua5.1 against every dump on disk and
compares its output with the same dump parsed by the production importer. This
is what makes the in-game test meaningful: when the client writes the export,
the only thing left unproven is the client, not the encoder.

    python3 lua_export_check.py
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))

from wowlab import codec, dumpio  # noqa: E402
from run_lab import dump_order  # noqa: E402

EXPORT_LUA = (LAB.parent.parent / "wow-character" / "router" / "hermes-addon"
              / "HermesAddon" / "Export.lua")

DRIVER = '''
local dumpPath, exportPath, outPath = ...
dofile(exportPath)
local Export = assert(_G.HermesExport, "Export.lua did not expose HermesExport")
dofile(dumpPath)
local payload = Export.build(HermesAddonDB.characters or {})
local file = assert(io.open(outPath, "w"))
file:write("HermesAddonDB = " .. Export.toLua(payload))
file:close()
'''

CHAR_KEYS = ["name", "nameFull", "level", "class", "classToken", "race", "raceToken",
             "faction", "zone", "subZone", "mapID", "x", "y", "bindLocation",
             "moneyCopper", "xp", "xpMax", "restedXp", "maxQuests"]


def run_lua(dump: Path, out: Path, tmp: Path) -> None:
    driver = tmp / "driver.lua"
    driver.write_text(DRIVER, encoding="utf-8")
    result = subprocess.run(["lua5.1", str(driver), str(dump), str(EXPORT_LUA), str(out)],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{dump.name}: lua failed\n{result.stderr}")


def compare(name: str, full: dict, lean: dict) -> list[str]:
    problems = []

    def check(ok, message):
        if not ok:
            problems.append(f"{name}: {message}")

    ch_full = full.get("character") or {}
    ch_lean = lean.get("character") or {}
    for key in CHAR_KEYS:
        check(ch_lean.get(key) == ch_full.get(key),
              f"character.{key}: lean={ch_lean.get(key)!r} full={ch_full.get(key)!r}")

    ids_full, _ = dumpio.wsync.quest_ids_from_block(full)
    expected = sorted({int(q) for q in ids_full})
    got = codec.decode(lean.get("questsCompleted") or "")
    check(got == expected, f"quest ids: lean {len(got)} vs full {len(expected)}")

    gear_full = [i for i in dumpio.as_list(full.get("equipment") or {})
                 if isinstance(i, dict) and i.get("slot") and i.get("id")]
    check(len(lean.get("equipment") or []) == len(gear_full),
          f"equipment rows: lean {len(lean.get('equipment') or [])} vs full {len(gear_full)}")

    bags_full = sum(len([i for i in dumpio.as_list(b.get("items") or {})
                         if isinstance(i, dict) and i.get("id") and i.get("slot") is not None])
                    for b in dumpio.as_list(full.get("bags") or {}) if isinstance(b, dict))
    bags_lean = sum(len(b.get("items") or []) for b in (lean.get("bags") or []))
    check(bags_lean == bags_full, f"bag items: lean {bags_lean} vs full {bags_full}")

    spells_full = sorted({s["id"] for s in dumpio.as_list(full.get("spells") or {})
                          if isinstance(s, dict) and isinstance(s.get("id"), (int, float))})
    check(list(lean.get("spells") or []) == spells_full,
          f"spells: lean {len(lean.get('spells') or [])} vs full {len(spells_full)}")

    stats_full = {k: v for k, v in (full.get("stats") or {}).items()
                  if isinstance(v, (int, float)) and not isinstance(v, bool)}
    check(dict(lean.get("stats") or {}) == stats_full, "stats differ")

    rep_full = sorted(r["name"] for r in dumpio.as_list(full.get("reputation") or {})
                      if isinstance(r, dict) and r.get("name"))
    rep_lean = sorted(r.get("name") for r in (lean.get("reputation") or []))
    check(rep_lean == rep_full, f"reputations: lean {len(rep_lean)} vs full {len(rep_full)}")

    talents_full = [n for n in dumpio.as_list((full.get("talents") or {}).get("nodes") or {})
                    if isinstance(n, dict) and n.get("spellID")]
    lean_nodes = (lean.get("talents") or {}).get("nodes") or []
    check(len(lean_nodes) == len(talents_full),
          f"talent nodes: lean {len(lean_nodes)} vs full {len(talents_full)}")

    for section, table, key in (("actionBars", "actionBars", "slot"),
                                ("auras", "auras", "id"),
                                ("cooldowns", "cooldowns", "id"),
                                ("currencies", "currencies", "id"),
                                ("macros", "macros", "name")):
        expected = [x for x in dumpio.as_list(full.get(table) or {})
                    if isinstance(x, dict) and x.get(key) is not None]
        got = lean.get(section) or []
        check(len(got) == len(expected), f"{section}: lean {len(got)} vs full {len(expected)}")

    friends = full.get("friends") or {}
    if isinstance(friends, dict) and friends.get("total") is not None:
        check((lean.get("friends") or {}).get("total") == friends.get("total"),
              f"friends.total: lean {(lean.get('friends') or {}).get('total')} vs {friends.get('total')}")
    loot = full.get("loot") or {}
    if isinstance(loot, dict):
        expected = [x for x in dumpio.as_list(loot.get("items") or {}) if isinstance(x, dict)]
        check(len((lean.get("loot") or {}).get("items") or []) == len(expected),
              "loot.items count")
    check(((lean.get("pet") or {}).get("exists")) == ((full.get("pet") or {}).get("exists")),
          "pet.exists")

    guild = full.get("guild") or {}
    if guild.get("inGuild"):
        members = [m for m in dumpio.as_list(guild.get("members") or {}) if isinstance(m, dict)]
        lean_guild = lean.get("guild")
        check(lean_guild is not None, "guild missing from export")
        if lean_guild:
            lean_members = lean_guild.get("members") or []
            check(len(lean_members) == len(members),
                  f"guild members: lean {len(lean_members)} vs full {len(members)}")
    return [p for p in problems if p]


def main() -> int:
    paths = sorted(dumpio.dumps(), key=dump_order)
    tmp = Path(tempfile.mkdtemp(prefix="lua-export-", dir=LAB / "out"))
    failures = 0
    blocks = 0
    for path in paths:
        out = tmp / (path.stem + ".lean.lua")
        try:
            run_lua(path, out, tmp)
        except RuntimeError as exc:
            print(f"FAIL  {path.name}: {exc}")
            failures += 1
            continue
        _db, full_chars = dumpio.parse_dump(path)
        _db2, lean_chars = dumpio.parse_dump(out)
        for key, full in full_chars.items():
            if not isinstance(full, dict):
                continue
            lean = lean_chars.get(key)
            if lean is None:
                print(f"FAIL  {path.name} {key}: missing from export")
                failures += 1
                continue
            blocks += 1
            problems = compare(f"{path.name} {key}", full, lean)
            if problems:
                failures += 1
                for problem in problems[:4]:
                    print("FAIL  " + problem)
    print(f"\n{len(paths)} dumps, {blocks} character blocks, {failures} failures")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
