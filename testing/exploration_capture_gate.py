#!/usr/bin/env python3
"""exploration_capture_gate.py — explored rectangles are named, or the zone says why not.

The capture stores fog-rectangle geometry; the import names it by joining each
rectangle to `WorldMapOverlay` on `(UiMapArtID, w, h, x, y)` and diffs the
zone's full rectangle set. Two failures are the whole point of this gate:

  * two overlay rows sharing one geometry key with different area sets. The
    shipped table really does this (art 2031 has five rows at `0|0|0|0`), so a
    last-write-wins map silently loses areas. The join must refuse to name an
    ambiguous key and count the rectangle as unresolved.
  * a rectangle with no overlay row. That is join drift, not unexplored ground:
    it is counted as unresolved and the zone may not claim completeness.

Plus the two honesty rules: a zone with zero rectangles must carry a reason,
and an absent section must be an explicit unknown, never an empty list that
reads as "nothing explored".

    python3 testing/exploration_capture_gate.py              # wiring + fixture join
    python3 testing/exploration_capture_gate.py --self-test  # planted defects must fail
    python3 testing/exploration_capture_gate.py --replay testing/fixtures/exploration/expected.json
    python3 testing/exploration_capture_gate.py --check-bindings
    python3 testing/exploration_capture_gate.py --header
    python3 testing/exploration_capture_gate.py --dump FILE --overlay CSV
    python3 testing/exploration_capture_gate.py --document FILE

The fixture overlay and dump are synthetic: they prove the arithmetic, not the
live client table. A checkout with no `WorldMapOverlay.csv` is the normal CI
case; the importer then refuses the join by name and this gate's fixture cases
still run.

Bindings: reads the fixture dump, the fixture overlay, the addon section, the
TOC, both contract docs and the importer (all inputs: each one moved must move
the verdict), and the expectation file below (source: hand-computed rows, not
tool output). Writes nothing.

Exit 0 green, 1 red, 2 usage or a dump the importer refuses by name.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "wow-character/router/notthott/Notthott"
MODULE = ADDON / "Sections/Exploration.lua"
TOC = ADDON / "Notthott.toc"
DUMP_FORMAT = ROOT / "wow-character/router/notthott/DUMP-FORMAT.md"
STATE_CONTRACT = ROOT / "wow-character/STATE-CONTRACT.md"
IMPORTER = ROOT / "wow-sync/router/scripts/wow_character_sync.py"
FIXTURES = ROOT / "testing/fixtures/exploration"
FIXTURE_DUMP = FIXTURES / "dump.lua"
FIXTURE_OVERLAY = FIXTURES / "overlay.csv"
BUILD = 70862

sys.path.insert(0, str(IMPORTER.parent))
import wow_character_sync as sync  # noqa: E402  (the join under test)


class GateError(Exception):
    """A named failure, not a traceback."""


# --------------------------------------------------------------- wiring checks
def lua_parses(path: Path):
    for name in ("lua", "lua5.1", "luajit"):
        found = shutil.which(name)
        if not found:
            continue
        done = subprocess.run([found, "-e", "assert(loadfile(%r))" % str(path)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            return True, f"{name}: parses"
        return False, (done.stderr or done.stdout).strip()
    return None, "no lua interpreter (lua, lua5.1, luajit) on this host"


def check_wiring(module_path=MODULE, toc_path=TOC, dump_doc=DUMP_FORMAT,
                 contract=STATE_CONTRACT, importer=IMPORTER):
    """The section is registered, reads once per map, and the contracts name it."""
    failures = []

    def check(name, ok, detail=""):
        if not ok:
            failures.append(f"{name}" + (f"  {detail}" if detail else ""))

    if not module_path.is_file():
        return [f"missing module: {module_path}"]
    text = module_path.read_text(encoding="utf-8")
    parses, detail = lua_parses(module_path)
    check("the addon parses the exploration section", parses is True, detail)
    check("the section registers itself",
          'addSection("exploration"' in text)
    check("the TOC loads the section",
          "Sections\\Exploration.lua" in toc_path.read_text(encoding="utf-8"))
    check("one GetExploredMapTextures call per zone map",
          text.count("pcall(api.GetExploredMapTextures") == 1,
          f"found {text.count('pcall(api.GetExploredMapTextures')}")
    check("no grid scan", "GetExploredAreaIDsAtPosition" not in text)
    check("the capture stamps the client build", "GetBuildInfo" in text)
    check("a zero-rect map carries a reason", "zone.reason" in text)
    check("a failed read carries its error", 'zone.error = "GetExploredMapTextures failed:' in text)
    check("DUMP-FORMAT.md documents the section",
          "## The `exploration` section" in dump_doc.read_text(encoding="utf-8"))
    importer_text = importer.read_text(encoding="utf-8")
    check("the importer owns the join",
          "def build_exploration_doc" in importer_text
          and "WorldMapOverlay.csv" in importer_text)
    check("STATE-CONTRACT.md names the exploration document",
          "-exploration.json" in contract.read_text(encoding="utf-8"))
    return failures


# ------------------------------------------------------------- document guard
def check_document(doc, path="document"):
    """Every claim a zone makes must be one the capture earned.

    Returns a list of named failures. This is the same rule the importer applies
    before it writes, so a hand-edited or older document cannot smuggle a
    completeness claim past a reader.
    """
    failures = []

    def fail(label, detail=""):
        failures.append(f"{path}: {label}" + (f"  {detail}" if detail else ""))

    if not isinstance(doc, dict):
        return [f"{path}: expected an object"]
    exploration = doc.get("exploration")
    if not isinstance(exploration, dict):
        return [f"{path}: no exploration object"]
    zones = exploration.get("zones")
    if not isinstance(zones, list):
        return [f"{path}: exploration.zones is not a list"]
    status = exploration.get("status")
    if status in ("absent", "unavailable", "join-unavailable"):
        if not exploration.get("reason"):
            fail(f"{status} without a reason")
        if zones:
            fail(f"{status} carries {len(zones)} zone(s); an absence is not a zero")
        return failures
    if status == "complete":
        for zone in zones:
            if not isinstance(zone, dict) or zone.get("status") not in ("complete", "no-fog"):
                fail("top-level complete with an incomplete zone",
                     str((zone or {}).get("uiMap") if isinstance(zone, dict) else zone))
                break
    seen = set()
    for index, zone in enumerate(zones):
        where = f"zones[{index}]"
        if not isinstance(zone, dict):
            fail(f"{where} is not an object")
            continue
        ui_map = zone.get("uiMap")
        if not isinstance(ui_map, int) or isinstance(ui_map, bool):
            fail(f"{where}.uiMap is not an integer")
        elif ui_map in seen:
            fail(f"{where}.uiMap is duplicated", str(ui_map))
        else:
            seen.add(ui_map)
        if not isinstance(zone.get("build"), int) or isinstance(zone.get("build"), bool):
            fail(f"{where}.build is not an integer")
        if zone.get("status") != "read-failed":
            if not isinstance(zone.get("explored"), list):
                fail(f"{where}.explored is not a list")
        unresolved = zone.get("unresolved")
        if unresolved is not None and (not isinstance(unresolved, int) or isinstance(unresolved, bool)):
            fail(f"{where}.unresolved is neither an integer nor null")
        if ("missing" not in zone or zone.get("missing") is None) and not zone.get("reason"):
            fail(f"{where} has neither a missing list nor a reason")
        if zone.get("rectsExplored") == 0 and not zone.get("reason"):
            fail(f"{where} has zero rectangles and no reason")
        if zone.get("status") == "complete" and unresolved:
            fail(f"{where} claims complete with {unresolved} unresolved rectangle(s)")
        if zone.get("missingTrusted") and unresolved:
            fail(f"{where} trusts `missing` with {unresolved} unresolved rectangle(s)")
        if zone.get("status") in ("no-fog", "complete") and unresolved != 0:
            fail(f"{where} is {zone.get('status')} with unresolved={unresolved!r}")
    return failures


# ------------------------------------------------------------------ join cases
# The expectations live in a fixture file, not in this module: a value written
# beside the join it checks is edited together with the join. They are hand
# worked out from the ten fixture overlay rows, and the file's `source` says so.
EXPECTED_PATH = FIXTURES / "expected.json"

# The declared reads. Every one is an input: moving it must move the verdict,
# which `--check-bindings` proves one at a time. This gate writes nothing.
BINDINGS = {
    "reads": (
        {"path": "testing/fixtures/exploration/dump.lua", "kind": "input", "varies": True,
         "note": "the rectangles; dropping one must move the resolved counts"},
        {"path": "testing/fixtures/exploration/overlay.csv", "kind": "input", "varies": True,
         "note": "the join table; collapsing its duplicate geometry must drop the ambiguity"},
        {"path": "wow-character/router/notthott/Notthott/Sections/Exploration.lua",
         "kind": "input", "varies": True,
         "note": "the capture; unregistering it must fail the wiring check"},
        {"path": "wow-character/router/notthott/Notthott/Notthott.toc", "kind": "input",
         "varies": True, "note": "the load order; removing the line must fail by name"},
        {"path": "wow-character/router/notthott/DUMP-FORMAT.md", "kind": "input",
         "varies": True, "note": "the section contract; dropping the heading must fail"},
        {"path": "wow-character/STATE-CONTRACT.md", "kind": "input", "varies": True,
         "note": "the document contract; dropping the file name must fail"},
        {"path": "wow-sync/router/scripts/wow_character_sync.py", "kind": "input",
         "varies": True, "note": "the join; dropping build_exploration_doc must fail"},
        {"path": "testing/fixtures/exploration/expected.json", "kind": "source",
         "varies": False,
         "note": "the single copy of the expectation, hand-computed from the fixture rows"},
    ),
    "writes": (),
}
CONTENT_CHECKED_AT = "2026-12-11"


def load_fixture():
    db, characters = sync.parse_dump(FIXTURE_DUMP)
    overlay = sync.load_overlay_table(FIXTURE_OVERLAY)
    return characters, overlay


def build_docs(characters, overlay, build=BUILD):
    return {key: sync.build_exploration_doc(key, block, FIXTURE_DUMP.name,
                                            overlay=overlay, overlay_build=build)
            for key, block in characters.items()}


def compare_case(key, doc, expected):
    """Compare one character's document with the hand-written table."""
    failures = []
    exploration = doc.get("exploration") or {}
    if exploration.get("status") != expected["status"]:
        failures.append(f"{key}.status: expected {expected['status']!r}, "
                        f"got {exploration.get('status')!r}")
    reason = exploration.get("reason") or ""
    if expected.get("reason_contains") and expected["reason_contains"] not in reason:
        failures.append(f"{key}.reason does not contain {expected['reason_contains']!r}: {reason!r}")
    zones = {zone.get("uiMap"): zone for zone in exploration.get("zones") or []}
    if set(zones) != set(expected["zones"]):
        failures.append(f"{key}.zones: expected {sorted(expected['zones'])}, "
                        f"got {sorted(value for value in zones if isinstance(value, int))}")
    for ui_map, want in expected["zones"].items():
        got = zones.get(ui_map)
        if not isinstance(got, dict):
            failures.append(f"{key}[{ui_map}]: missing")
            continue
        for field in ("status", "explored", "missing", "unresolved",
                      "missingTrusted", "rectsExplored", "rectsDefined", "areasDefined"):
            if field in want and got.get(field) != want[field]:
                failures.append(f"{key}[{ui_map}].{field}: expected {want[field]!r}, "
                                f"got {got.get(field)!r}")
        if want.get("reason_contains") and want["reason_contains"] not in (got.get("reason") or ""):
            failures.append(f"{key}[{ui_map}].reason does not contain "
                            f"{want['reason_contains']!r}: {got.get('reason')!r}")
        if "reasons" in want:
            got_reasons = sorted(entry.get("reason") for entry in got.get("unresolvedRects") or [])
            if got_reasons != sorted(want["reasons"]):
                failures.append(f"{key}[{ui_map}].unresolvedRects: expected "
                                f"{sorted(want['reasons'])}, got {got_reasons}")
    return failures


def load_expected(path=EXPECTED_PATH):
    """The hand-computed expectation, with its source named.

    Zone keys arrive as JSON strings and are converted back to the integers the
    documents carry, so a comparison cannot pass on a string key by accident.
    """
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not str(document.get("source") or "").strip():
        raise GateError(f"{path} names no source; an expectation says where its rows came from")
    characters = {}
    for key, want in (document.get("characters") or {}).items():
        zones = {}
        for ui_map, zone in (want.get("zones") or {}).items():
            zones[int(ui_map)] = zone
        characters[key] = {**want, "zones": zones}
    if not characters:
        raise GateError(f"{path} holds no expectations")
    return characters


def fixture_failures(fixtures=None, expected=None):
    characters, overlay = load_fixture() if fixtures is None else fixtures
    expected = load_expected() if expected is None else expected
    docs = build_docs(characters, overlay)
    failures = []
    for key, want in expected.items():
        doc = docs.get(key)
        if doc is None:
            failures.append(f"{key}: no document was built")
            continue
        failures.extend(compare_case(key, doc, want))
        failures.extend(check_document(doc, path=key))
    return failures


# ------------------------------------------------------------------- self-test
def _temp_dump(chars, path):
    """Serialise the fixture characters as a NotthottDB Lua file (plain data)."""
    def lua(value):
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, str):
            return json.dumps(value)
        if isinstance(value, list):
            return "{ " + ", ".join(lua(item) for item in value) + " }"
        if isinstance(value, dict):
            return "{ " + ", ".join(f"[{json.dumps(str(k))}] = {lua(v)}"
                                    for k, v in value.items()) + " }"
        raise GateError(f"cannot serialise {type(value).__name__}")
    path.write_text("NotthottDB = " + lua({"characters": chars}) + "\n", encoding="utf-8")


def self_test():
    print("self-test: planting defects...")
    failures = []
    checked = 0

    def require_red(name, problems, needle):
        nonlocal checked
        checked += 1
        if not problems:
            failures.append(f"{name}: the gate stayed green")
        elif not any(needle in problem for problem in problems):
            failures.append(f"{name}: expected a failure containing {needle!r}, got {problems}")

    # 1. Wiring: a section that never registers, and a TOC that never lists it.
    with tempfile.TemporaryDirectory(prefix="exploration-gate-") as tmp:
        tmp = Path(tmp)
        module = tmp / "Exploration.lua"
        module.write_text(MODULE.read_text(encoding="utf-8").replace(
            'ns.Snapshot.addSection("exploration"', "-- removed"), encoding="utf-8")
        toc = tmp / "Notthott.toc"
        toc.write_text(TOC.read_text(encoding="utf-8").replace(
            "Sections\\Exploration.lua", ""), encoding="utf-8")
        problems = check_wiring(module_path=module, toc_path=toc)
        require_red("planted: unregistered section", problems, "registers itself")
        require_red("planted: unlisted TOC entry", problems, "TOC loads the section")

    # 2. Document guard: each honesty rule, planted one at a time.
    characters, overlay = load_fixture()
    expected = load_expected()
    probe = sync.build_exploration_doc("Probe-6796", characters["Probe-6796"],
                                       FIXTURE_DUMP.name, overlay=overlay, overlay_build=BUILD)
    zones = probe["exploration"]["zones"]

    claimed = copy.deepcopy(probe)
    claimed["exploration"]["zones"][0]["status"] = "complete"
    require_red("planted: unresolved reported as complete",
                check_document(claimed, "planted"), "claims complete")

    trusted = copy.deepcopy(probe)
    trusted["exploration"]["zones"][0]["missingTrusted"] = True
    require_red("planted: missing trusted with unresolved rectangles",
                check_document(trusted, "planted"), "trusts `missing`")

    no_reason = copy.deepcopy(probe)
    zero = next(zone for zone in no_reason["exploration"]["zones"]
                if zone.get("rectsExplored") == 0 and zone["uiMap"] == 1413)
    zero.pop("reason", None)
    require_red("planted: zero rectangles without a reason",
                check_document(no_reason, "planted"), "zero rectangles and no reason")

    absence = copy.deepcopy(probe)
    absence["exploration"]["status"] = "absent"
    absence["exploration"]["zones"] = []
    absence["exploration"].pop("reason", None)
    require_red("planted: absence without a reason",
                check_document(absence, "planted"), "absent without a reason")

    # 3. The join itself: drop one of the two rows that share 50|10|0|0. A
    #    last-write-wins reader would still answer the same, but the fixture
    #    expectation says "ambiguous", so the comparison must notice.
    with tempfile.TemporaryDirectory(prefix="exploration-gate-") as tmp:
        tmp = Path(tmp)
        overlay_rows = FIXTURE_OVERLAY.read_text(encoding="utf-8").splitlines()
        collapsed = [row for row in overlay_rows if not row.startswith("6,")]
        overlay_path = tmp / "overlay.csv"
        overlay_path.write_text("\n".join(collapsed) + "\n", encoding="utf-8")
        overlay_collapsed = sync.load_overlay_table(overlay_path)
        docs = build_docs(characters, overlay_collapsed)
        require_red("planted: duplicate geometry collapsed",
                    compare_case("Probe-6796", docs["Probe-6796"], expected["Probe-6796"]),
                    "unresolved")

        # And a dump that loses its unmatched rectangle must also move the answer.
        chars = copy.deepcopy(characters)
        chars["Probe-6796"]["exploration"]["zones"]["1411"]["exploredRects"] = [
            [10, 10, 0, 0], [20, 10, 0, 0], [50, 10, 0, 0]]
        moved = build_docs(chars, overlay)
        require_red("planted: unmatched rectangle removed",
                    compare_case("Probe-6796", moved["Probe-6796"], expected["Probe-6796"]),
                    "unresolved")

    print(f"self-test: {checked} planted defect(s)")
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        print(f"FAIL — {len(failures)} self-test problem(s)")
        return 1
    print("PASS — every planted defect was refused by name")
    return 0


# ------------------------------------------------------------ replay / bindings
def replay(path):
    """Compare the fixture documents against a hand-written expectation file."""
    try:
        expected = load_expected(path)
    except (OSError, ValueError, GateError) as error:
        print(f"replay: cannot read {path}: {error}", file=sys.stderr)
        return 2
    fixtures = load_fixture()
    failures = fixture_failures(fixtures=fixtures, expected=expected)
    by_case = {}
    for failure in failures:
        by_case.setdefault(failure.split(".", 1)[0], []).append(failure)
    characters, _ = fixtures
    for key in expected:
        if not any(key in failure for failure in failures):
            print(f"ok   {key}: agrees with {path}")
        else:
            print(f"FAIL {key}: {len(by_case.get(key, []))} disagreement(s)")
    for failure in failures:
        print(f"     {failure}")
    print(f"replay: {len(expected) - len(by_case)}/{len(expected)} case(s) agree with {path}")
    return 1 if failures else 0


def check_bindings():
    """Move each declared read and require the verdict to move with it."""
    problems = []
    characters, overlay = load_fixture()
    expected = load_expected()

    def prove(label, mutated_characters, mutated_overlay, needle):
        moved = fixture_failures(fixtures=(mutated_characters, mutated_overlay),
                                 expected=expected)
        if not moved:
            problems.append(f"{label}: moving the input left the gate green")
        elif not any(needle in failure for failure in moved):
            problems.append(f"{label}: expected a failure containing {needle!r}, got {moved[:3]}")
        else:
            print(f"PASS - bindings: {label}")

    # The dump is an input: dropping the unmatched rectangle changes the counts.
    chars = copy.deepcopy(characters)
    chars["Probe-6796"]["exploration"]["zones"]["1411"]["exploredRects"] = [
        [10, 10, 0, 0], [20, 10, 0, 0], [50, 10, 0, 0]]
    prove("the dump's rectangles reach the verdict", chars, overlay, "unresolved")

    # The overlay is an input: collapsing the duplicate geometry drops the ambiguity.
    with tempfile.TemporaryDirectory(prefix="exploration-bindings-") as tmp:
        rows = FIXTURE_OVERLAY.read_text(encoding="utf-8").splitlines()
        collapsed = [row for row in rows if not row.startswith("6,")]
        path = Path(tmp) / "overlay.csv"
        path.write_text("\n".join(collapsed) + "\n", encoding="utf-8")
        prove("the overlay's duplicate row reaches the verdict", characters,
              sync.load_overlay_table(path), "unresolved")

    # The capture, the TOC, both contracts and the importer are inputs: each is
    # mutated in a temp copy and its wiring check must fail by name.
    mutations = (
        ("the capture registers itself", MODULE, 'ns.Snapshot.addSection("exploration"',
         "-- removed", "registers itself"),
        ("the TOC loads the section", TOC, "Sections\\Exploration.lua", "", "TOC loads the section"),
        ("DUMP-FORMAT.md documents the section", DUMP_FORMAT,
         "## The `exploration` section", "## Removed", "DUMP-FORMAT.md documents"),
        ("STATE-CONTRACT.md names the document", STATE_CONTRACT, "-exploration.json",
         "-removed.json", "STATE-CONTRACT.md names"),
        ("the importer owns the join", IMPORTER, "def build_exploration_doc",
         "def removed_exploration_doc", "the importer owns the join"),
    )
    for label, path, needle, replacement, wanted in mutations:
        with tempfile.TemporaryDirectory(prefix="exploration-bindings-") as tmp:
            copy_path = Path(tmp) / path.name
            text = path.read_text(encoding="utf-8")
            if needle not in text:
                problems.append(f"{label}: {path} no longer carries {needle!r}")
                continue
            copy_path.write_text(text.replace(needle, replacement, 1), encoding="utf-8")
            if path == MODULE:
                wiring = check_wiring(module_path=copy_path)
            elif path == TOC:
                wiring = check_wiring(toc_path=copy_path)
            elif path == DUMP_FORMAT:
                wiring = check_wiring(dump_doc=copy_path)
            elif path == STATE_CONTRACT:
                wiring = check_wiring(contract=copy_path)
            else:
                wiring = check_wiring(importer=copy_path)
            if not any(wanted in failure for failure in wiring):
                problems.append(f"{label}: mutating {path.name} did not fail the wiring check")
            else:
                print(f"PASS - bindings: {label}")

    if problems:
        for problem in problems:
            print(f"FAIL - {problem}")
        return 1
    print(f"PASS - {len(BINDINGS['reads']) - 1}/{len(BINDINGS['reads']) - 1} declared reads "
          f"proven to reach the answer (the expectation file is the source, not an input)")
    return 0


def header():
    """Provenance: where the rows come from, and when they were last read."""
    try:
        build = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                               capture_output=True, text=True).stdout.strip()
    except OSError:
        build = ""
    print(json.dumps({"header": {
        "source": "testing/fixtures/exploration (synthetic dump and overlay rows)",
        "build": f"testing/exploration_capture_gate.py at {build or 'no-git'}",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "content_checked_at": CONTENT_CHECKED_AT,
        "bindings": {read["path"]: read["varies"] for read in BINDINGS["reads"]},
        "writes": list(BINDINGS["writes"]),
    }}))
    return 0


# ------------------------------------------------------------------------ main
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="exploration_capture_gate — explored rectangles are named, or the zone says why not")
    parser.add_argument("--self-test", action="store_true",
                        help="plant each defect and require the gate to refuse it")
    parser.add_argument("--replay", metavar="FILE",
                        help="compare the fixture documents against an expectation file")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove every declared read reaches the verdict")
    parser.add_argument("--header", action="store_true", help="print the header as JSON")
    parser.add_argument("--dump", help="a dump to join and judge")
    parser.add_argument("--overlay", help="WorldMapOverlay.csv to join against")
    parser.add_argument("--document", help="an existing exploration document to judge")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.replay:
        return replay(args.replay)
    if args.check_bindings:
        return check_bindings()
    if args.header:
        return header()

    failures = check_wiring()
    if args.document:
        try:
            doc = json.loads(Path(args.document).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"FAIL — cannot read {args.document}: {exc}")
            return 2
        failures.extend(check_document(doc, path=args.document))
    elif args.dump:
        try:
            _, characters = sync.parse_dump(args.dump)
        except sync.DumpRefusal as refusal:
            print(f"FAIL — {refusal.code}: {refusal.detail}")
            return 2
        overlay = sync.load_overlay_table(args.overlay) if args.overlay else None
        for key, block in characters.items():
            doc = sync.build_exploration_doc(key, block, Path(args.dump).name,
                                             overlay=overlay,
                                             overlay_build=BUILD if overlay is not None else None)
            failures.extend(check_document(doc, path=key))
            status = doc["exploration"]["status"]
            unresolved = sum(zone.get("unresolved") or 0
                             for zone in doc["exploration"]["zones"])
            print(f"exploration {key}: {status}, unresolved rectangles {unresolved}")
    else:
        failures.extend(fixture_failures())

    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        print(f"FAIL — {len(failures)} exploration problem(s)")
        return 1
    print("PASS — explored rectangles are named by the overlay join, and every "
          "unnamed rectangle refuses completeness")
    return 0


if __name__ == "__main__":
    sys.exit(main())
