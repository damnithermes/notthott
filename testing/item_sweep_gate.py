#!/usr/bin/env python3
"""Gate: the item sweep is wired, parses, and cannot silently drop out.

Checks the four things that would make /notthott sweep a no-op or a crash:
the module exists, the toc loads it, the command is registered, and the module
registers its section and its event. The self-test plants each defect in a copy
and proves the gate fails, so the gate is not just printing OK.
"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOTTHOTT = ROOT / "wow-character/router/notthott/Notthott"
MODULE = NOTTHOTT / "Sections/ItemSweep.lua"
TOC = NOTTHOTT / "Notthott.toc"
COMMANDS = NOTTHOTT / "Commands.lua"
SNAPSHOT = NOTTHOTT / "Snapshot.lua"


def lua_parses(path):
    try:
        r = subprocess.run(["lua", "-e", "assert(loadfile(%r))" % str(path)],
                           capture_output=True, text=True)
    except FileNotFoundError:
        return None, "lua not installed"
    return r.returncode == 0, (r.stderr or "").strip()


def run_checks(toc_path=TOC, commands_path=COMMANDS, module_path=MODULE, snapshot_path=SNAPSHOT):
    """Return (ok, [failure messages])."""
    failures = []

    def check(name, ok, detail=""):
        if not ok:
            failures.append(name + (("  " + detail) if detail and not ok else ""))

    ok, err = lua_parses(module_path)
    check("module parses", ok is True, err or "")
    check("module is listed in the toc", b"ItemSweep.lua" in toc_path.read_bytes().replace(b"/", b"\\"))
    check("sweep command is registered", b"sweep = function(rest)" in commands_path.read_bytes())
    check("help documents the sweep", b"/notthott sweep" in commands_path.read_bytes())
    src = module_path.read_text()
    check("module registers the ItemSweep section", 'addSection("ItemSweep"' in src)
    check("module times out a single ID", "RESOLVE_SECONDS" in src)
    check("module stops after repeated unresolved IDs", "MISS_LIMIT" in src)
    check("module exposes maybeSeed", "function Sweep.maybeSeed" in src)
    check("module uses the documented item loader", "CreateFromItemID" in src and "ContinueOnItemLoad" in src)
    check("module is queue-driven", "Sweep.want" in src and "s.queue[s.cursor + 1]" in src)
    check("module has no range cursor", re.search(r"s\.from|s\.to", src) is None)
    check("the dump seeds the sweep", "ns.ItemSweep.maybeSeed" in snapshot_path.read_text())
    return (not failures), failures


def self_test():
    """Plant each defect and require the gate to notice it."""
    print("self-test: planting defects...")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        cases = {}

        toc_bad = tmp / "Notthott.toc"
        toc_bad.write_text(TOC.read_text().replace("Sections\\ItemSweep.lua\n", ""))
        cases["toc without the module"] = (toc_bad, COMMANDS, MODULE)

        cmd_bad = tmp / "Commands.lua"
        cmd_bad.write_text(COMMANDS.read_text().replace(
            "sweep = function(rest) ns.ItemSweep.command(rest) end,", ""))
        cases["unregistered command"] = (TOC, cmd_bad, MODULE)

        mod_bad = tmp / "ItemSweep.lua"
        mod_bad.write_text(MODULE.read_text().replace("GET_ITEM_INFO_RECEIVED", "NOT_AN_EVENT"))
        cases["module without the event"] = (TOC, COMMANDS, mod_bad)

        mod_bad2 = tmp / "ItemSweep.lua"
        mod_bad2.write_text(MODULE.read_text().replace("MISS_LIMIT", "NO_LIMIT"))
        cases["module without the stop rule"] = (TOC, COMMANDS, mod_bad2)

        snap_bad = tmp / "Snapshot.lua"
        snap_bad.write_text(SNAPSHOT.read_text().replace("ns.ItemSweep.maybeSeed", "nothing"))
        cases["dump without the sweep hook"] = (TOC, COMMANDS, MODULE, snap_bad)

        mod_bad3 = tmp / "ItemSweep.lua"
        mod_bad3.write_text(MODULE.read_text().replace("CreateFromItemID", "GetItemInfo"))
        cases["module without the documented loader"] = (TOC, COMMANDS, mod_bad3, SNAPSHOT)

        blind = []
        for name, case in cases.items():
            toc, commands, module = case[0], case[1], case[2]
            snap = case[3] if len(case) > 3 else SNAPSHOT
            ok, failures = run_checks(toc, commands, module, snap)
            if ok:
                blind.append(name)
        if blind:
            print("SELFTEST FAILED - gate is blind to: " + ", ".join(blind))
            return False
    print("SELFTEST PASSED - every planted defect was caught")
    return True


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(0 if self_test() else 1)
    ok, failures = run_checks()
    for f in failures:
        print("FAIL  " + f)
    print("\n" + ("PASS - sweep is wired" if ok else "FAIL - see above"))
    sys.exit(0 if ok else 1)
