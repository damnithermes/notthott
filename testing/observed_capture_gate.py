#!/usr/bin/env python3
"""Gate: the client's thrown-away answers are captured, imported and shape-pinned.

Runs the real addon section (Compat, Items, Loot, XpGains, Observed) against a
stubbed client whose events are a recorded session of three kills, one turn-in
and one group kill, then runs the real importer on the resulting dump and reads
back `<slug>/<given>-observed.json`.

Properties the gate protects:
  * the section, its TOC entry, its export projection and its docs are wired;
  * XP rows carry target-time identity, solo-safe group counts and an auditable
    amount/expected multiplier -- the acceptance session's five lines are pinned;
  * hostile units and drops land in the dump once per guid / once per message;
  * the item-query path is inert with no operator id file (zero requests), and
    bounded to ten paced requests when the file supplies ids;
  * the importer writes the same rows to wow-character/<slug>/ and refuses a
    malformed row.

    python3 testing/observed_capture_gate.py
    python3 testing/observed_capture_gate.py --self-test
    python3 testing/observed_capture_gate.py --replay
    python3 testing/observed_capture_gate.py --check-bindings
    python3 testing/observed_capture_gate.py --header
    python3 testing/observed_capture_gate.py --json

--self-test plants defects (an XP line with no group size is one of them) and
requires the gate to fail on each by name; the clean inputs must still pass.
--replay compares the captured document field by field against
testing/fixtures/observed/expected.json, a table derived by hand from the
session, and --check-bindings flips each declared read and requires the answer
to move.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "testing"))
from addon_harness import lua_literal, lua_interpreter  # noqa: E402
import import_stress  # noqa: E402  (the dump emitter and importer runner)

ADDON = ROOT / "wow-character" / "router" / "notthott" / "Notthott"
FIXTURES = ROOT / "testing" / "fixtures" / "observed"
DRIVER = FIXTURES / "driver.lua"
SESSION = FIXTURES / "session.json"
IMPORTER = ROOT / "wow-sync" / "router" / "scripts" / "wow_character_sync.py"
ABSENT = "absent (api)"
OPERATOR_IDS = [287025, 274641, 275042]
EXPECT = FIXTURES / "expected.json"
BUILD = "observed-capture-gate/1"
CONTENT_CHECKED = "2026-12-11"

BINDINGS = {
    "reads": {
        "session": ("testing/fixtures/observed/session.json — the recorded event list "
                    "fired at the real section; every captured row and count varies "
                    "with it"),
        "module": ("Notthott/Sections/Observed.lua — the section under test: its "
                   "events, caps, instance maps and query pacing are the static "
                   "findings"),
        "toc": ("Notthott/Notthott.toc — the section and the operator id file must "
                "both be listed"),
        "ids": ("Notthott/ObservedIds.lua — the shipped id file must start inert, and "
                "the ids it carries are what bounds the item-query path"),
        "export": ("Notthott/Export.lua — the lean export must carry snapshot.observed"),
        "format": ("wow-character/router/notthott/DUMP-FORMAT.md — names the observed "
                   "section and the two pinned item ids"),
        "contract": ("wow-character/STATE-CONTRACT.md — names the <given>-observed.json "
                     "document the importer writes"),
        "importer": ("wow-sync/router/scripts/wow_character_sync.py — the observed "
                     "mapping the dump is imported through"),
    },
    "writes": ["ok", "failures"],
}


def header() -> dict:
    """Provenance: the session, the dump built from it, and the importer that read it."""
    return {
        "source": [
            str(SESSION) + " (the committed event list the capture is fired with)",
            "the dump the numbers came from: import_stress.dump({'Elan-6796': block}) "
            "written as Notthott.lua with addonVersion 0.28.0",
            str(DRIVER) + " (fires the session at the real addon files)",
            str(IMPORTER) + " (imports the dump and writes <given>-observed.json)",
        ],
        "build": BUILD,
        "generated_at": "input-derived; no clock read",
        "content_checked_at": CONTENT_CHECKED,
        "bindings": BINDINGS,
    }

PATHS = {
    "module": ADDON / "Sections" / "Observed.lua",
    "toc": ADDON / "Notthott.toc",
    "ids": ADDON / "ObservedIds.lua",
    "export": ADDON / "Export.lua",
    "format": ROOT / "wow-character" / "router" / "notthott" / "DUMP-FORMAT.md",
    "contract": ROOT / "wow-character" / "STATE-CONTRACT.md",
    "importer": IMPORTER,
}

# The acceptance session, recomputed here from the fixture's own event list.
EXPECTED_XP = [
    {"amount": 340, "kind": "kill", "groupSize": 1, "level": 58, "targetLevel": 58},
    {"amount": 410, "kind": "kill", "groupSize": 1, "level": 58, "targetLevel": 59},
    {"amount": 6386, "kind": "quest", "groupSize": 1, "level": 58, "targetLevel": ABSENT},
    {"amount": 380, "kind": "kill", "groupSize": 1, "level": 59, "targetLevel": 59},
    {"amount": 500, "kind": "kill", "groupSize": 5, "level": 59, "targetLevel": 60},
]
XP_FIELDS = ("time", "amount", "level", "zone", "subzone", "groupSize", "targetLevel", "kind", "npcId", "mobLevel", "elite", "partyMembers", "multiplier", "expected", "expectedSource")
UNIT_FIELDS = ("entryGUID", "npcId", "level", "classification", "elite", "mapID", "zone")
DROP_FIELDS = ("npcId", "itemId", "count", "time")
EVENTS = ("CHAT_MSG_COMBAT_XP_GAIN", "QUEST_TURNED_IN", "PLAYER_TARGET_CHANGED",
          "CHAT_MSG_LOOT", "LOOT_READY", "LOOT_OPENED", "PLAYER_LOGIN")


# ------------------------------------------------------------------ Lua runner
def run_capture(fixture: dict, ids=None, addon_dir: Path = ADDON) -> dict:
    """Fire the fixture's events at the real section and return its JSON line."""
    lua, _, _ = lua_interpreter()
    source = (
        "NOTTHOTT_FIXTURE = " + lua_literal(fixture) + "\n"
        + "NOTTHOTT_ADDON_DIR = " + lua_literal(str(addon_dir)) + "\n"
        + ("NOTTHOTT_IDS = " + lua_literal(ids) + "\n" if ids is not None else "")
        + DRIVER.read_text(encoding="utf-8")
    )
    done = subprocess.run([lua, "-"], input=source, capture_output=True,
                          text=True, timeout=60)
    if done.returncode != 0:
        raise RuntimeError("lua capture failed: " + (done.stderr or done.stdout).strip())
    for line in done.stdout.splitlines():
        if line.startswith("OBSERVED_JSON "):
            return json.loads(line[len("OBSERVED_JSON "):])
    raise RuntimeError("capture printed no OBSERVED_JSON line: " + done.stdout.strip()[:200])


def lua_parses(path: Path):
    try:
        done = subprocess.run(["lua", "-e", "assert(loadfile(%r))" % str(path)],
                              capture_output=True, text=True)
    except FileNotFoundError:
        return None, "lua not installed"
    return done.returncode == 0, (done.stderr or "").strip()


# ------------------------------------------------------------- static wiring
def check_static(texts: dict) -> list:
    failures = []
    src = texts["module"]
    ok, err = lua_parses(PATHS["module"])
    if ok is not True:
        failures.append("module does not parse  " + (err or ""))
    if "Sections\\Observed.lua" not in texts["toc"]:
        failures.append("toc does not list Sections\\Observed.lua")
    if "ObservedIds.lua" not in texts["toc"]:
        failures.append("toc does not list the operator id file")
    if 'addWindowSection("observed"' not in src:
        failures.append("module does not register the observed section")
    if "observed = snapshot.observed" not in texts["export"]:
        failures.append("lean export does not carry observed")
    for event in EVENTS:
        if '"%s"' % event not in src:
            failures.append("module does not listen to " + event)
    for token in ("MAX_QUERIES = 10", "QUERY_GAP = 2", "NOTTHOTT_OBSERVED_IDS"):
        if token not in src:
            failures.append("module lost " + token)
    # The ids come from an explicit table, never a numeric range. Queries are
    # paced one at a time through C_Timer.After, never inside a loop.
    body = src[src.find("function Observed.queryIds"):src.find("local function guarded")]
    if re.search(r"for\s+\w+\s*=\s*\d+\s*,", src):
        failures.append("module iterates a numeric range")
    if "C_Timer.After(Observed.QUERY_GAP" not in body:
        failures.append("query path is not paced through C_Timer.After")
    if body.count('callFirst({ "C_Item.GetItemInfo", "GetItemInfo" }, id)') != 1:
        failures.append("query path does not have exactly one known-id call site")
    if "build_observed_doc" not in texts["importer"] or "-observed.json" not in texts["importer"]:
        failures.append("importer has no observed mapping")
    maps = set(re.findall(r"\[(\d+)\] = true", src.split("Observed.INSTANCE_MAPS", 1)[-1].split("\n", 1)[0]))
    if maps != {"229", "230", "289", "329", "429"}:
        failures.append("INSTANCE_MAPS is not the dungeon model's five maps: %r" % sorted(maps))
    plan = ROOT / "wow-leveling" / "router" / "dungeon-plan" / "README.md"
    if plan.is_file() and "230/229/289/329/429" not in plan.read_text(encoding="utf-8"):
        failures.append("INSTANCE_MAPS disagrees with the dungeon plan's spawn maps")
    for key, needle in (("format", "71139"), ("format", "70862"),
                        ("format", "The `observed` section"),
                        ("contract", "<given>-observed.json")):
        if needle not in texts[key]:
            failures.append("%s is missing %r" % (key, needle))
    if "NOTTHOTT_OBSERVED_IDS = {}" not in texts["ids"]:
        failures.append("the shipped id file is not inert")
    return failures


# --------------------------------------------------------------- captured shape
def check_capture(cap: dict, expected=None) -> list:
    failures = []
    expected = EXPECTED_XP if expected is None else expected
    obs = cap.get("observed")
    if not isinstance(obs, dict):
        return ["capture has no observed section (absent is never zero)"]

    xp = obs.get("xp")
    if not isinstance(xp, list):
        return ["observed.xp is not a list"]
    if len(xp) != len(expected):
        failures.append("observed.xp: expected %d lines, got %d" % (len(expected), len(xp)))
    times = []
    for i, row in enumerate(xp):
        for field in XP_FIELDS:
            if field not in row:
                failures.append("observed.xp[%d]: missing field %s" % (i, field))
        if "time" in row:
            times.append(row["time"])
        want = expected[i] if i < len(expected) else {}
        for field, value in want.items():
            if row.get(field) != value:
                failures.append("observed.xp[%d].%s: expected %r, got %r"
                                % (i, field, value, row.get(field)))
        if row.get("kind") == "kill":
            if row.get("mobLevel") == 0:
                failures.append("observed.xp[%d].mobLevel: zero is not a mob level" % i)
            if row.get("mobLevel") != want.get("targetLevel"):
                failures.append("observed.xp[%d].mobLevel: lost buffered level" % i)
            elite = ([True, False, None, False, True] + [None] * len(xp))[i]
            if row.get("elite") is not elite:
                failures.append("observed.xp[%d].elite: lost buffered classification" % i)
            want_npc = ([101, 202, None, 202, 303] + [None] * len(xp))[i]
            if row.get("npcId") != want_npc:
                failures.append("observed.xp[%d].npcId: target identity expected %r, got %r (never loot)"
                                % (i, want_npc, row.get("npcId")))
        if isinstance(row.get("partyMembers"), (int, float)) and row.get("groupSize") != row["partyMembers"] + 1:
            failures.append("observed.xp[%d]: groupSize must include self" % i)
        if row.get("kind") == "kill":
            baselines = [670, 352, None, 340, 714]
            baseline = (baselines + [1] * len(xp))[i]
            if row.get("expected") != baseline:
                failures.append("observed.xp[%d]: expected XP baseline %s" % (i, baseline))
            if not isinstance(row.get("multiplier"), (int, float)) or abs(row["multiplier"] - row["amount"] / baseline) > 1e-10:
                failures.append("observed.xp[%d]: multiplier must be amount / expected" % i)
        if row.get("kind") == "quest" and row.get("multiplier") != 1.03:
            failures.append("observed.xp[%d]: quest bonus must remain visible as multiplier 1.03" % i)
        if row.get("groupSize") == 0:
            failures.append("observed.xp[%d].groupSize: a zero is not an absent group" % i)
    if any(not isinstance(t, (int, float)) for t in times):
        failures.append("observed.xp: a row has no numeric timestamp")
    elif len(set(times)) != len(times) or times != sorted(times):
        failures.append("observed.xp: timestamps are not distinct and ascending")

    units = obs.get("units")
    if not isinstance(units, list):
        failures.append("observed.units is not a list")
    else:
        guids = []
        for i, row in enumerate(units):
            for field in UNIT_FIELDS:
                if field not in row:
                    failures.append("observed.units[%d]: missing field %s" % (i, field))
            guids.append(row.get("entryGUID"))
        if len(set(guids)) != len(guids):
            failures.append("observed.units: a guid was recorded twice in one session")
        if [r.get("npcId") for r in units] != [101, 202, 303]:
            failures.append("observed.units: npc ids are not [101, 202, 303]")
        if [r.get("elite") for r in units] != [True, False, True]:
            failures.append("observed.units: elite flags do not match the classifications")
        if any(r.get("mapID") != 230 for r in units):
            failures.append("observed.units: a row is outside the five instance maps")

    drops = obs.get("drops")
    if not isinstance(drops, list):
        failures.append("observed.drops is not a list")
    elif drops != [{"npcId": 303, "itemId": 287025, "count": 1,
                    "time": drops[0].get("time")}]:
        failures.append("observed.drops: %r" % (drops,))
    else:
        for field in DROP_FIELDS:
            if field not in drops[0]:
                failures.append("observed.drops[0]: missing field %s" % field)

    for key in ("caps", "dropped", "messages", "api", "mapsSeen", "queries"):
        if not isinstance(obs.get(key), dict):
            failures.append("observed.%s is missing the bounded-buffer summary" % key)
    if obs.get("api", {}).get("lootSlots") != ABSENT:
        failures.append("api.lootSlots does not name the absent loot-slot readers")
    if obs.get("queries", {}).get("requested") != 0:
        failures.append("queries.requested is not zero with no operator id file")
    if cap.get("idQueries"):
        failures.append("item-query path made %d request(s) with no id file" % len(cap["idQueries"]))
    if cap.get("timerLog"):
        failures.append("query timers scheduled with no id file")
    return failures


# ---------------------------------------------------------- query path bounds
def check_query_path(with_ids: dict, with_many: dict) -> list:
    failures = []
    queries = with_ids.get("idQueries") or []
    if len(queries) != 3:
        failures.append("expected 3 requests for 3 operator ids, got %d" % len(queries))
    ids = [q.get("id") for q in queries]
    if sorted(ids) != sorted(OPERATOR_IDS):
        failures.append("requests went to ids outside the operator's file: %r" % ids)
    log = with_ids.get("timerLog") or []
    if len(log) != 3:
        failures.append("expected 3 paced query timers, got %d" % len(log))
    if any(t.get("delay", 0) < 2 for t in log):
        failures.append("a query was scheduled less than 2 seconds after the last")
    ats = [q.get("at") for q in queries]
    if any(b - a < 2 for a, b in zip(ats, ats[1:])):
        failures.append("two requests were less than 2 seconds apart")
    if (with_ids.get("observed") or {}).get("queries", {}).get("requested") != 3:
        failures.append("queries ledger does not record the 3 requests")

    many = with_many.get("idQueries") or []
    if len(many) > 10:
        failures.append("more than 10 requests in one session: %d" % len(many))
    if len(many) != 10:
        failures.append("the 12-id operator file should yield 10 requests, got %d" % len(many))
    return failures


# ------------------------------------------------------------- importer path
def make_dump(observed) -> str:
    block = import_stress.char("Elan", level=58, nameFull="Elan Sleazebagano")
    block["dumpedAt"] = 1796271377
    block["reason"] = "manual"
    block["addonVersion"] = "0.28.0"
    block["errors"] = []
    if observed is not None:
        block["observed"] = observed
    return import_stress.dump({"Elan-6796": block})


def run_importer(text: str, root: Path):
    (root / "wow-sync" / "state").mkdir(parents=True, exist_ok=True)
    dump = root / "Notthott.lua"
    dump.write_text(text, encoding="utf-8", newline="")
    done = subprocess.run(
        [sys.executable, str(IMPORTER), "--dump", str(dump), "--root", str(root),
         "--no-render", "--force"],
        capture_output=True, text=True, timeout=300)
    try:
        manifest = json.loads(done.stdout)
    except (ValueError, TypeError):
        manifest = {}
    return done, manifest


def check_importer(observed) -> list:
    failures = []
    with tempfile.TemporaryDirectory(prefix="observed-import-") as tmp:
        root = Path(tmp) / "root"
        done, manifest = run_importer(make_dump(observed), root)
        if done.returncode != 0:
            failures.append("importer exited %d: %s"
                            % (done.returncode, (done.stderr or done.stdout).strip()[-300:]))
            return failures
        if not manifest.get("ok"):
            failed = [c.get("label") for c in manifest.get("checks", []) if not c.get("ok")]
            failures.append("importer refused the dump (manifest.ok false): %s" % failed)
        entries = manifest.get("characters") or []
        entry = next((e for e in entries if isinstance(e, dict)), {})
        if entry.get("observed") != {"xp": 5, "units": 3, "drops": 1}:
            failures.append("manifest entry does not count the observed rows: %r" % entry.get("observed"))
        path = root / "wow-character" / "elan-sleazebagano" / "elan-observed.json"
        if not path.is_file():
            failures.append("importer wrote no <given>-observed.json")
            return failures
        doc = json.loads(path.read_text(encoding="utf-8"))
        for key in ("xp", "units", "drops", "totals"):
            if key not in doc:
                failures.append("observed document is missing %s" % key)
        if doc.get("totals") != {"xp": 5, "units": 3, "drops": 1}:
            failures.append("observed document totals are wrong: %r" % doc.get("totals"))
        for name, fields in (("xp", XP_FIELDS), ("units", UNIT_FIELDS), ("drops", DROP_FIELDS)):
            for i, row in enumerate(doc.get(name) or []):
                for field in fields:
                    if field not in row:
                        failures.append("%s[%d]: imported row has no %s" % (name, i, field))
        xp = doc.get("xp") or []
        if xp != observed["xp"]:
            failures.append("imported XP rows differ from the captured rows")
        if [r.get("groupSize") for r in xp] != [1, 1, 1, 1, 5]:
            failures.append("imported XP lines lost their group sizes")
        if [r.get("amount") for r in xp] != [340, 410, 6386, 380, 500]:
            failures.append("imported XP lines lost their amounts")
    return failures


def check_explicit_empty() -> list:
    """No instance time is an explicit empty section, never a missing one."""
    failures = []
    cap = run_capture({"case": "login only", "clock": 1796271377,
                       "state0": {"group": 1, "playerLevel": 58, "zone": "Stormwind City",
                                  "subzone": "", "instanceID": None, "instanceType": "none"},
                       "events": [{"event": "PLAYER_LOGIN", "advance": 1}]})
    obs = cap.get("observed")
    if not isinstance(obs, dict):
        return ["login-only session has no observed section"]
    for key in ("xp", "units", "drops"):
        if obs.get(key) != []:
            failures.append("login-only session's observed.%s is not an explicit empty list" % key)
    if cap.get("idQueries"):
        failures.append("login-only session made an item request")
    with tempfile.TemporaryDirectory(prefix="observed-empty-") as tmp:
        root = Path(tmp) / "root"
        done, manifest = run_importer(make_dump(obs), root)
        path = root / "wow-character" / "elan-sleazebagano" / "elan-observed.json"
        if done.returncode == 0 and path.is_file():
            doc = json.loads(path.read_text(encoding="utf-8"))
            if any(doc.get(k) != [] for k in ("xp", "units", "drops")):
                failures.append("importer turned an explicit empty into a non-empty document")
        else:
            failures.append("importer wrote no document for an explicit empty capture")
    return failures


def check_xp_regressions() -> list:
    import copy
    failures = []
    fixture = json.loads(SESSION.read_text())
    # XP then quest event must produce the same diagnostic as quest then XP.
    reverse = copy.deepcopy(fixture)
    events = reverse["events"]
    index = next(i for i, step in enumerate(events) if step.get("event") == "QUEST_TURNED_IN")
    events[index], events[index + 1] = events[index + 1], events[index]
    row = run_capture(reverse)["observed"]["xp"][2]
    if row.get("questId") != 8464 or row.get("multiplier") != 1.03:
        failures.append("reverse quest event order lost quest identity/bonus")
    # World targets are buffered too; units[] remains instance-only. Loot can
    # name a different creature between targeting and XP without contaminating it.
    world = copy.deepcopy(fixture)
    world["state0"].update(instanceID=1, instanceType="none")
    first = next(i for i, step in enumerate(world["events"])
                 if step.get("event") == "CHAT_MSG_COMBAT_XP_GAIN")
    world["events"].insert(first, {"state": {"guid": "Creature-0-1-0-1-999-AB"},
                                     "event": "LOOT_READY"})
    cap = run_capture(world)
    row = cap["observed"]["xp"][0]
    if row.get("npcId") != 101 or row.get("mobLevel") != 58 or cap["observed"]["units"]:
        failures.append("world kill buffer lost identity or borrowed loot identity")
    # A fresh session with no target cannot borrow even a known loot-window GUID.
    cold = {"state0": fixture["state0"], "events": [
        {"event": "PLAYER_LOGIN"}, {"event": "LOOT_READY"},
        {"event": "CHAT_MSG_COMBAT_XP_GAIN", "args": ["Kobold dies, you gain 340 experience."]}]}
    row = run_capture(cold)["observed"]["xp"][0]
    if any(row.get(k) != ABSENT for k in ("npcId", "mobLevel", "elite", "multiplier")):
        failures.append("cold session inferred hostile identity from loot")
    # Every reader's semantics, including solo-zero and party count excluding self.
    for reader, raw, size in (("GetNumPartyMembers", 0, 1), ("GetNumPartyMembers", 4, 5),
                              ("GetNumSubgroupMembers", 4, 5), ("GetNumRaidMembers", 10, 10),
                              ("GetNumGroupMembers", 0, 1), ("GetNumGroupMembers", 5, 5)):
        fx = copy.deepcopy(cold)
        fx["groupReader"] = reader
        fx["state0"]["group"] = raw
        row = run_capture(fx)["observed"]["xp"][0]
        if row.get("partyMembers") != size - 1 or row.get("groupSize") != size or row.get("groupCountRaw") != raw:
            failures.append("group semantics failed for %s raw=%s" % (reader, raw))
    return failures


# ----------------------------------------------------------- replay and bindings
def _compare_rows(name: str, got, want) -> list:
    """Exact row-by-row comparison; every moved key is named, not just counted."""
    if not isinstance(got, list) or not isinstance(want, list):
        return ["%s: expected a list, got %r" % (name, got)]
    problems = []
    if len(got) != len(want):
        problems.append("%s: expected %d row(s), got %d" % (name, len(want), len(got)))
    for index, (mine, theirs) in enumerate(zip(got, want)):
        if mine == theirs:
            continue
        if not isinstance(mine, dict) or not isinstance(theirs, dict):
            problems.append("%s[%d]: expected %r, got %r" % (name, index, theirs, mine))
            continue
        keys = sorted(set(mine) | set(theirs))
        for key in keys:
            if mine.get(key) != theirs.get(key):
                problems.append("%s[%d].%s: expected %r, got %r"
                                % (name, index, key, theirs.get(key), mine.get(key)))
    return problems


def replay(fixture: Path | None = None) -> int:
    """The captured document against a hand-derived table, field by field.

    `testing/fixtures/observed/expected.json` was written from the session's own
    event list and the pinned baselines, as its `source` says; it is not dumped
    from this tool. It also pins the sha256 of the session it was derived from,
    so editing the session forces the table to be re-derived instead of quietly
    disagreeing with it.
    """
    path = Path(fixture or EXPECT)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print("FAIL replay: %s: %s" % (path, error))
        return 1
    raw = SESSION.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if document.get("input_sha256") != digest:
        print("FAIL replay: the fixture was derived from a different session "
              "(table says sha256 %s, session is %s); re-derive the table"
              % (document.get("input_sha256"), digest))
        return 1
    try:
        cap = run_capture(json.loads(raw))
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print("FAIL replay: %s" % error)
        return 1
    obs = cap.get("observed")
    expected = document.get("expected") or {}
    if not isinstance(obs, dict):
        print("FAIL replay: the capture has no observed section")
        return 1
    problems = []
    for section in ("xp", "units", "drops"):
        problems += _compare_rows(section, obs.get(section), expected.get(section))
    for field in ("caps", "dropped", "messages", "mapsSeen", "api", "queries"):
        if obs.get(field) != expected.get(field):
            problems.append("%s: expected %r, got %r"
                            % (field, expected.get(field), obs.get(field)))
    for field in ("idQueries", "timerLog"):
        if cap.get(field) != expected.get(field):
            problems.append("%s: expected %r, got %r"
                            % (field, expected.get(field), cap.get(field)))
    if problems:
        for line in problems[:40]:
            print("FAIL replay: " + line)
        if len(problems) > 40:
            print("FAIL replay: ... %d more difference(s)" % (len(problems) - 40))
        print("FAIL replay: %d difference(s) from %s" % (len(problems), path))
        return 1
    print("PASS replay: %d XP row(s), %d unit(s) and %d drop(s) — every field, "
          "the bounded-buffer counts and the quiet query ledger — match %s "
          "(hand-derived, session sha256 %s)"
          % (len(obs["xp"]), len(obs["units"]), len(obs["drops"]),
             path.name, digest[:12]))
    return 0


def check_bindings() -> int:
    """Every declared read must reach the answer: one flip per read, by name.

    The static reads flip a file and require their finding to appear by name.
    The session flip edits one XP line and requires the captured amount to move.
    The id file is proven twice: its shipped form must stay inert, and supplying
    operator ids must turn the quiet query path into three paced requests. A read
    whose movement changes nothing is decorative.
    """
    texts = texts_now()
    session = json.loads(SESSION.read_text())
    baseline = check_static(texts)
    if baseline:
        print("FAIL check-bindings: the clean tree already fails static checks: %s"
              % baseline)
        return 1

    def static_after(**over):
        return check_static(dict(texts, **over))

    flips: dict[str, tuple] = {
        "module": (baseline, static_after(module=texts["module"].replace(
            "MAX_QUERIES = 10", "MAX_QUERIES = 11")), "MAX_QUERIES = 10"),
        "toc": (baseline, static_after(toc=texts["toc"].replace(
            "Sections\\Observed.lua\n", "")), "toc does not list"),
        "ids (inert)": (baseline, static_after(ids=texts["ids"].replace(
            "NOTTHOTT_OBSERVED_IDS = {}", "NOTTHOTT_OBSERVED_IDS = { 1 }")),
            "not inert"),
        "export": (baseline, static_after(export=texts["export"].replace(
            "observed = snapshot.observed,", "")), "lean export"),
        "format": (baseline, static_after(format=texts["format"].replace(
            "71139", "")), "format is missing"),
        "contract": (baseline, static_after(contract=texts["contract"].replace(
            "<given>-observed.json", "")), "contract is missing"),
        "importer": (baseline, static_after(importer=texts["importer"].replace(
            "build_observed_doc", "nothing")), "no observed mapping"),
    }

    try:
        quiet = run_capture(session)
        edited = json.loads(json.dumps(session))
        step = next(s for s in edited["events"]
                    if (s.get("args") or [""])[0].find("gain 340 experience") >= 0)
        step["args"][0] = step["args"][0].replace("gain 340 experience",
                                                  "gain 341 experience")
        louder = run_capture(edited)
        paced = run_capture(session, ids=OPERATOR_IDS)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print("FAIL check-bindings: %s" % error)
        return 1
    flips["session"] = ([row.get("amount") for row in quiet["observed"]["xp"]],
                        [row.get("amount") for row in louder["observed"]["xp"]], 341)
    flips["ids (query path)"] = (
        [query.get("id") for query in quiet.get("idQueries") or []],
        [query.get("id") for query in paced.get("idQueries") or []],
        OPERATOR_IDS[0])
    if len(paced.get("timerLog") or []) != len(OPERATOR_IDS):
        print("FAIL check-bindings: the paced path scheduled %d timer(s) for %d id(s)"
              % (len(paced.get("timerLog") or []), len(OPERATOR_IDS)))
        return 1

    stuck = []
    for name, (before, after, needle) in sorted(flips.items()):
        text = after if isinstance(after, str) else " ".join(str(x) for x in after)
        if before == after or str(needle) not in text:
            stuck.append(name)
    if stuck:
        print("FAIL check-bindings: these reads changed nothing or lost their "
              "finding by name: %s" % ", ".join(stuck))
        return 1
    print("PASS check-bindings: %d varying reads each moved the answer by name "
          "(%s); %d declared output fields"
          % (len(flips), ", ".join(sorted(flips)), len(BINDINGS["writes"])))
    return 0


# ------------------------------------------------------------------ composite
def texts_now():
    return {key: path.read_text(encoding="utf-8") for key, path in PATHS.items()}


def run_checks(texts=None, capture=None, with_ids=None, with_many=None,
               importer_observed=None, skip_dynamic=False):
    texts = texts_now() if texts is None else texts
    failures = ["static: " + f for f in check_static(texts)]
    if skip_dynamic:
        return (not failures), failures
    cap = capture if capture is not None else run_capture(json.loads(SESSION.read_text()))
    failures += ["shape: " + f for f in check_capture(cap)]
    ids = with_ids if with_ids is not None else run_capture(
        json.loads(SESSION.read_text()), ids=OPERATOR_IDS)
    many = with_many if with_many is not None else run_capture(
        json.loads(SESSION.read_text()), ids=list(range(287025, 287037)))
    failures += ["query: " + f for f in check_query_path(ids, many)]
    observed = importer_observed if importer_observed is not None else cap.get("observed")
    # Pin the shape of the exact section handed to the importer, so a planted
    # defect is named even when the importer refuses the whole dump.
    if observed is not None:
        failures += ["shape: " + f for f in check_capture(
            {"observed": observed, "idQueries": [], "timerLog": []})]
    failures += ["import: " + f for f in check_importer(observed)]
    failures += ["empty: " + f for f in check_explicit_empty()]
    failures += ["regression: " + f for f in check_xp_regressions()]
    return (not failures), failures


# ------------------------------------------------------------------- self-test
def self_test():
    """Plant defects; each must turn the gate red and name the defect."""
    texts = texts_now()
    cap = run_capture(json.loads(SESSION.read_text()))
    ids = run_capture(json.loads(SESSION.read_text()), ids=OPERATOR_IDS)
    many = run_capture(json.loads(SESSION.read_text()), ids=list(range(287025, 287037)))
    print("self-test: planting defects...")

    zero_group = json.loads(json.dumps(cap["observed"]))
    zero_group["xp"][0]["groupSize"] = 0
    zero_mob = json.loads(json.dumps(cap["observed"]))
    zero_mob["xp"][0]["mobLevel"] = 0
    loot_npc = json.loads(json.dumps(cap["observed"]))
    loot_npc["xp"][0]["npcId"] = cap["observed"]["drops"][0]["npcId"]
    bad_xp = json.loads(json.dumps(cap["observed"]))
    del bad_xp["xp"][0]["groupSize"]

    cases = [
        ("zero solo groupSize", dict(importer_observed=zero_group), "groupSize"),
        ("zero mobLevel", dict(importer_observed=zero_mob), "mobLevel"),
        ("XP npcId borrowed from loot", dict(importer_observed=loot_npc), "never loot"),
        ("an XP line with no group size",
         dict(importer_observed=bad_xp), "groupSize"),
        ("the section missing from the toc",
         dict(texts=dict(texts, toc=texts["toc"].replace("Sections\\Observed.lua\n", "")),
              skip_dynamic=True), "toc does not list"),
        ("the lean export dropping observed",
         dict(texts=dict(texts, export=texts["export"].replace("observed = snapshot.observed,", "")),
              skip_dynamic=True), "lean export"),
        ("an eleventh item query",
         dict(texts=dict(texts, module=texts["module"].replace("MAX_QUERIES = 10", "MAX_QUERIES = 11")),
              skip_dynamic=True), "MAX_QUERIES = 10"),
        ("a one-second query gap",
         dict(texts=dict(texts, module=texts["module"].replace("QUERY_GAP = 2", "QUERY_GAP = 1")),
              skip_dynamic=True), "QUERY_GAP = 2"),
        ("a request with no id file",
         dict(capture=dict(cap, idQueries=[{"id": 1, "at": 1}])), "no id file"),
        ("a duplicated unit guid",
         dict(capture=dict(cap, observed=dict(cap["observed"], units=cap["observed"]["units"] * 2))),
         "twice in one session"),
        ("the importer losing its mapping",
         dict(texts=dict(texts, importer=texts["importer"].replace("build_observed_doc", "nothing")),
              skip_dynamic=True), "no observed mapping"),
        ("an instance map outside the five",
         dict(texts=dict(texts, module=texts["module"].replace("[429] = true", "[999] = true")),
              skip_dynamic=True), "five maps"),
    ]
    clean = dict(texts=texts, capture=cap, with_ids=ids, with_many=many)
    failed = 0
    for label, overrides, needle in cases:
        args = dict(clean)
        args.update(overrides)
        ok, failures = run_checks(**args)
        if ok:
            failed += 1
            print("FAIL  self-test missed: %s (gate stayed green)" % label)
        elif not any(needle in f for f in failures):
            failed += 1
            print("FAIL  self-test missed: %s (red without naming %r)" % (label, needle))
        else:
            print("ok    %s -> red by name (%s)" % (label, needle))

    ok, failures = run_checks(**clean)
    if not ok:
        failed += 1
        print("FAIL  clean inputs fail the gate: " + "; ".join(failures))
    if failed:
        print("SELFTEST FAILED - %d defect(s) not caught" % failed)
        return 1
    print("SELFTEST PASSED - %d planted defects caught, clean inputs pass" % len(cases))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", nargs="?", metavar="EXPECTED",
                    const=str(EXPECT), default=None)
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.replay:
        return replay(Path(args.replay))
    if args.check_bindings:
        return check_bindings()
    if args.header:
        print(json.dumps({"header": header()}, indent=2, sort_keys=True))
        return 0
    try:
        ok, failures = run_checks()
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print("FAIL observed-capture: %s" % exc)
        return 1
    if args.json:
        print(json.dumps({"header": header(), "ok": ok, "failures": failures},
                         indent=2, sort_keys=True))
    else:
        for line in failures:
            print("FAIL  " + line)
        print("\n" + ("PASS - observed capture is wired, captured and imported" if ok
                      else "FAIL - see above"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
