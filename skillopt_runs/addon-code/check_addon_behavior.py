#!/usr/bin/env python3
"""Behavioral checks for the WowMcp/HermesAddon addon code.

Usage: /usr/bin/python3 check_addon_behavior.py <addon-dir> <syntax|harness|flight|auctions|parser>
Prints PASS or FAIL plus a short reason. Used as a SkillOpt command-backed task.
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import lupa.lua51 as lua51

ADDON = Path(sys.argv[1])
MODE = sys.argv[2]
HARNESS = Path("/home/ian/src/wow-tools/wow-mcp/addon/tests/run_addon.py")
PARSER = Path("/home/ian/.hermes/skills/wow-forever/addon/scripts/parse_dump.py")


def fail(reason):
    print(f"FAIL: {reason}")
    raise SystemExit(1)


def lua_files():
    return sorted(ADDON.rglob("*.lua"))


def run_harness():
    out = Path(tempfile.mkdtemp(prefix="skillopt-addon-")) / "dump.lua"
    env = os.environ.copy()
    env["CB_ADDON_DIR"] = str(ADDON)
    proc = subprocess.run(
        ["/usr/bin/python3", str(HARNESS), "forever", str(out)],
        env=env, text=True, capture_output=True,
    )
    if proc.returncode != 0:
        fail("harness exit " + str(proc.returncode) + " " + proc.stderr[-400:])
    if "section errors: 0" not in proc.stdout:
        fail("harness reported section errors")
    if not out.exists() or out.stat().st_size == 0:
        fail("harness produced no dump")
    return out


def parse_summary(dump):
    proc = subprocess.run(
        ["python3", str(PARSER), str(dump), "--summary"],
        text=True, capture_output=True,
    )
    return proc.stdout + proc.stderr


if MODE == "syntax":
    if not lua_files():
        fail("no lua files")
    proc = subprocess.run(["luac", "-p", *[str(p) for p in lua_files()]],
                          text=True, capture_output=True)
    if proc.returncode != 0:
        fail(proc.stderr[-500:])
    print(f"PASS: {len(lua_files())} lua files")
elif MODE in ("harness", "flight"):
    dump = run_harness()
    if MODE == "flight":
        summary = parse_summary(dump)
        if "flightPaths" not in summary or "ambientAt" not in summary:
            fail("flightPaths.ambientAt absent from dump summary")
        print("PASS: frame-free flightPaths captured")
    else:
        print("PASS: harness clean")
elif MODE == "auctions":
    lua = lua51.LuaRuntime()
    lua.execute("""
    ns = {
      Compat = {
        plain = function(v) return v end,
        callFirst = function(names, ...)
          for _, name in ipairs(names) do
            local fn = _G
            for part in string.gmatch(name, "[^%.]+") do fn = fn and fn[part] end
            if type(fn) == "function" then
              local r = {fn(...)}
              if #r > 0 then return r end
            end
          end
        end,
        firstValue = function(names, ...)
          local r = ns.Compat.callFirst(names, ...); return r and r[1] or nil
        end,
      },
      Items = { nameFromLink = function(link) return "Item " .. tostring(link) end },
      Snapshot = {
        current = function() return _G.WowMcpDB or {} end,
        windowCaptured = function() end,
        refreshOnDump = function(name, fn) _G.refresh = fn end,
      },
    }
    C_AuctionHouse = {
      GetOwnedAuctions = function() return {
        { itemKey = { itemID = 12359 }, itemLink = "item:12359", quantity = 2,
          buyoutAmount = 500, status = 0, auctionID = 1 },
      } end,
      GetBids = function() return {
        { itemKey = { itemID = 17635 }, itemLink = "item:17635", bidAmount = 1000, auctionID = 2 },
      } end,
    }
    time = function() return 1000 end
    WowMcpDB = {}
    """)
    lua.globals().ADDON_DIR = str(ADDON)
    try:
        lua.execute('local fn = assert(loadfile(ADDON_DIR .. "/Sections/AuctionAmbient.lua")); fn("HermesAddon", ns)')
    except Exception as exc:
        fail("AuctionAmbient.lua load error: " + str(exc))
        raise
    result = lua.globals().refresh({"prices": {}})
    owned = result["owned"] if result else None
    bids = result["bids"] if result else None
    if not owned or not bids or len(owned) != 1 or len(bids) != 1:
        fail("owned/bids not captured")
    if result["ownedAt"] != 1000 or result["bidsAt"] != 1000:
        fail("timestamps missing")
    print("PASS: frame-free owned auctions and bids captured")
elif MODE == "parser":
    # Regression: a future cooldown readyAt must not set the dump age. Age must
    # anchor on dumpedAt and stay positive, even when a cooldown is due later.
    import datetime as _dt
    now = int(_dt.datetime.now(_dt.timezone.utc).timestamp())
    dumped = now - 3600  # dumped one hour ago
    dump = Path(tempfile.mkdtemp(prefix="skillopt-parser-")) / "dump.lua"
    dump.write_text(
        f'HermesAddonDB = {{\n'
        f'  ["characters"] = {{\n'
        f'    ["Douglas"] = {{\n'
        f'      ["addonVersion"] = "0.20.2",\n'
        f'      ["dumpedAt"] = {dumped},\n'
        f'      ["cooldowns"] = {{\n'
        f'        {{ ["name"] = "Cozy Sleeping Bag", ["id"] = 211527,\n'
        f'           ["readyAt"] = {now + 2400}, ["kind"] = "item" }},\n'
        f'      }},\n'
        f'    }},\n'
        f'  }},\n'
        f'}}\n'
    )
    summary = parse_summary(dump)
    # age must be positive (anchored on dumpedAt), not negative from readyAt
    match = re.search(r"age (-?\d+) min", summary)
    if not match:
        fail("summary did not print an age")
    age = int(match.group(1))
    if age < 0:
        fail(f"negative age {age}: future readyAt leaked into capture time")
    if "dumpedAt=%d" % dumped not in summary:
        fail("summary did not anchor age on dumpedAt")
    if age < 50 or age > 70:
        fail(f"unexpected age {age} min for 60-min-old dump")
    print("PASS: parser age anchored on dumpedAt, ignores future cooldown readyAt")
else:
    fail("unknown mode " + MODE)
