#!/usr/bin/env python3
"""addon_harness.py — prove the addon probes' arithmetic on a stubbed client.

Two in-game cards are blocked on a sitting: t_54a21635 (exploration) and
t_b7dc3d8a (Legacy points). Their *reads* need the client; their arithmetic
does not. This harness starts a Lua 5.1 interpreter, installs a stub global
table from a JSON fixture, loads the real addon files under a minimal ns shim,
runs the probe driver, and checks the emitted JSON against expectations that
Python computes independently from the same fixture.

    python3 testing/addon_harness.py              # three stub cases + digest
    python3 testing/addon_harness.py --self-test  # plant defects, require red

What it proves, and what it does not:

* PROVES: the addon's C_Traits reads, the balance/spent/earned arithmetic, the
  rectangle-to-area join, and that an absent API or a nil field is emitted as
  absent (never a fabricated 0) — for the stubbed shapes in the fixtures.
* DOES NOT PROVE: t_b7dc3d8a's "GetTreeCurrencyInfo balance matches the Legacy
  UI" and "per-node ranks/max ranks/next-rank costs match the Legacy UI", nor
  t_54a21635's runtime field names, GetExploredAreaIDsAtPosition semantics,
  grid-scan timing or 70862<->71139 geometry match. Those need one in-game run;
  the harness must not pretend otherwise.

The checked run writes nothing: no client install, no network, no HOME writes,
no temp files. Only --self-test copies the harness and fixtures into TMPDIR to
plant defects. Exit 0 clean, 1 on any failure.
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

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURES = ROOT / "testing" / "fixtures" / "addon"
DEFAULT_ADDON = ROOT / "wow-character" / "router" / "notthott" / "Notthott"
CASES = ("case1_all_present.json", "case2_nil_field.json", "case3_absent_api.json")
PROBE_FILES = ("probe.lua",)
# What this harness's answer is bound to: the stubs it invents the inputs from,
# and the addon files whose arithmetic it exercises. A changed stub is a
# different claim, so the binding is declared, not inferred.
BINDINGS = {
    "fixtures": "testing/fixtures/addon/",
    "addon": "wow-character/router/notthott/Notthott/",
}
# The addon files the driver loads; the arithmetic they contain is the subject.
ADDON_FILES = ("Compat.lua", "TraitTree.lua", "LegacyDiscovery.lua", "Sections/Legacy.lua")
MISSING = object()


class HarnessError(Exception):
    """A named failure, not a traceback."""


# --------------------------------------------------------------- Lua 5.1 runner
def lua_interpreter():
    """Return (path, description, refusals); refuse a 5.4-only lua by name.

    WoW's parser is 5.1-derived: `loadstring` and global `unpack` are the
    semantic canaries, not just the _VERSION string. luajit is the fallback.
    """
    refusals = []
    for name in ("lua", "luajit"):
        found = shutil.which(name)
        if not found:
            refusals.append(f"{name}: not installed")
            continue
        try:
            probe = subprocess.run(
                [found, "-e", 'io.write(_VERSION, " ", tostring(loadstring ~= nil), " ", tostring(unpack ~= nil))'],
                capture_output=True, text=True, timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            refusals.append(f"{name}: {exc}")
            continue
        answer = probe.stdout.strip()
        if probe.returncode == 0 and answer == "Lua 5.1 true true":
            return found, f"{found} ({name}, Lua 5.1: loadstring/unpack present)", refusals
        refusals.append(f"{name}: 5.4-only interpreter ({answer or probe.stderr.strip()})")
    raise HarnessError("no Lua 5.1 interpreter; refused by name: " + "; ".join(refusals))


def lua_quote(text: str) -> str:
    escaped = []
    for char in text:
        code = ord(char)
        if char == "\\":
            escaped.append("\\\\")
        elif char == '"':
            escaped.append('\\"')
        elif 0 <= code < 32 or code == 127:
            escaped.append("\\%03d" % code)
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def lua_literal(value) -> str:
    """A JSON value -> a Lua 5.1 literal. JSON null becomes nil (absent)."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return "%.14g" % value
    if isinstance(value, str):
        return lua_quote(value)
    if isinstance(value, list):
        return "{" + ", ".join(lua_literal(item) for item in value) + "}"
    if isinstance(value, dict):
        parts = []
        for key in sorted(value):
            parts.append("[" + lua_quote(str(key)) + "]=" + lua_literal(value[key]))
        return "{" + ", ".join(parts) + "}"
    raise HarnessError(f"fixture: cannot encode {type(value).__name__} as Lua")


def run_probe(lua: str, fixture_path: Path, fixtures_dir: Path, addon_dir: Path) -> dict:
    driver = (fixtures_dir / "probe.lua").read_text(encoding="utf-8")
    source = (
        "NOTTHOTT_FIXTURE = " + lua_literal(json.loads(fixture_path.read_text(encoding="utf-8"))) + "\n"
        + "NOTTHOTT_ADDON_DIR = " + lua_literal(str(addon_dir)) + "\n"
        + driver
    )
    done = subprocess.run([lua, "-"], input=source, capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise HarnessError(f"lua probe failed on {fixture_path.name}: {done.stderr.strip() or done.stdout.strip()}")
    for line in done.stdout.splitlines():
        if line.startswith("PROBE_JSON "):
            return json.loads(line[len("PROBE_JSON "):])
    raise HarnessError(f"lua probe on {fixture_path.name} printed no PROBE_JSON line: {done.stdout.strip()!r}")


# --------------------------------------------------- independent expectations
def plain(value):
    if isinstance(value, (str, int, float, bool)) and value is not None:
        return value
    return None


def num(value, path):
    """A number is required here; a string where a number belongs is a defect."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HarnessError(f"{path}: expected number, got {type(value).__name__} {value!r}")
    return value


def drop_none(mapping: dict) -> dict:
    return {key: value for key, value in mapping.items() if value is not None}


def enum_names(globals_: dict) -> dict:
    enum = globals_.get("Enum") or {}
    values = enum.get("TraitConfigType") if isinstance(enum, dict) else None
    if not isinstance(values, dict):
        return {}
    return {value: key for key, value in values.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)}


def candidate_types(names: dict) -> list:
    if names:
        return sorted(value for value, name in names.items() if name not in ("Invalid", "Combat"))
    return list(range(16))


def expected_discovery(fx: dict) -> dict:
    globals_ = fx["globals"]
    enums = []
    enum = globals_.get("Enum") or {}
    for enum_name, values in (enum.items() if isinstance(enum, dict) else []):
        if not isinstance(values, dict):
            continue
        whole = "legacy" in enum_name.lower() or enum_name in ("TraitConfigType", "TraitSystemID")
        for key, value in values.items():
            if (whole or "legacy" in str(key).lower()) and plain(value) is not None:
                enums.append(f"Enum.{enum_name}.{key}={plain(value)}")
    frames, frame_config_ids = [], []
    for name in sorted(globals_):
        spec = globals_[name]
        if not isinstance(spec, dict) or "legacy" not in name.lower() or "GetObjectType" not in spec:
            continue
        fields = {key: value for key, value in spec.items()
                  if key not in ("GetObjectType", "IsShown") and plain(value) is not None}
        frames.append({"name": name, "shown": spec.get("IsShown") is True, "fields": fields})
        config_id = fields.get("configID")
        if isinstance(config_id, (int, float)) and not isinstance(config_id, bool):
            frame_config_ids.append(config_id)
    return {"enums": sorted(enums), "frames": frames, "frameConfigIDs": sorted(frame_config_ids)}


def find_configs(traits: dict, names: dict, extra_ids: list) -> list:
    """Mirror Sections/Legacy.lua findConfigs, from the fixture alone."""
    found, seen = [], set()
    by_type = traits.get("GetConfigsByType") if "GetConfigsByType" in traits else None
    if isinstance(by_type, dict):
        for config_type in candidate_types(names):
            ids = by_type.get(str(config_type))
            if isinstance(ids, list):
                for config_id in ids:
                    if plain(config_id) is not None and config_id not in seen:
                        seen.add(config_id)
                        found.append((config_id, names.get(config_type, str(config_type))))
    for config_id in extra_ids:
        if plain(config_id) is not None and config_id not in seen:
            seen.add(config_id)
            found.append((config_id, "frame"))
    return found


def read_config(traits: dict, config_id, type_name: str) -> dict | None:
    """Mirror Legacy.readConfig + TraitTree.currencies/nodeEntry, from the fixture."""
    info = (traits.get("GetConfigInfo") or {}).get(str(config_id))
    if not isinstance(info, dict):
        return None
    config = {
        "configID": plain(config_id), "type": plain(info.get("type")),
        "typeName": plain(type_name), "name": plain(info.get("name")),
        "trees": [], "currencies": [], "nodes": [],
    }
    currencies_by_tree = traits.get("GetTreeCurrencyInfo") or {}
    for tree_id in info.get("treeIDs") or []:
        for currency in currencies_by_tree.get(str(tree_id)) or []:
            config["currencies"].append(drop_none({
                "currencyID": plain(currency.get("traitCurrencyID")),
                "treeID": plain(tree_id),
                "available": plain(currency.get("quantity")),
                "spent": plain(currency.get("spent")),
                "max": plain(currency.get("maxQuantity")),
            }))
        points, count = 0, 0
        for node_id in (traits.get("GetTreeNodes") or {}).get(str(tree_id)) or []:
            node = (traits.get("GetNodeInfo") or {}).get(str(node_id))
            if not isinstance(node, dict) or node.get("isVisible") is False:
                continue
            if (node.get("maxRanks") or 0) <= 0:
                continue
            active = node.get("activeRank")
            rank = plain(active if active is not None else node.get("currentRank"))
            if rank is None:
                rank = 0
            config["nodes"].append(drop_none({
                "nodeID": plain(node_id), "rank": rank,
                "maxRank": plain(node.get("maxRanks")), "tree": "tree " + str(tree_id),
            }))
            points += num(rank, f"C_Traits.GetNodeInfo[{node_id}].activeRank")
            count += 1
        config["trees"].append({
            "name": "tree " + str(tree_id), "treeID": plain(tree_id),
            "points": points, "nodes": count,
        })
    return config


def ranks_for(configs: list, tree_id) -> int | float | None:
    name = "tree " + str(tree_id)
    total, seen = 0, False
    for config in configs:
        for node in config["nodes"]:
            if node.get("tree") == name:
                seen = True
                total += num(node["rank"], f"nodes[{name}].rank")
    return total if seen else None


def expected_rollup(configs: list) -> dict | None:
    """balance = client's quantity; spent = client's counter or Σ ranks; earned derived."""
    currencies = [currency for config in configs for currency in config["currencies"]]
    if not currencies:
        return None
    first_currency = currencies[0]
    tid = first_currency.get("treeID")
    path = f"C_Traits.GetTreeCurrencyInfo[{tid}][0].quantity"
    balance = (num(first_currency["available"], path)
               if first_currency.get("available") is not None else None)
    by_tree, total, known = [], 0, True
    for currency in currencies:
        spent = currency.get("spent")
        source = "client"
        if spent is not None:
            spent = num(spent, f"C_Traits.GetTreeCurrencyInfo[{currency.get('treeID')}].spent")
        else:
            spent = ranks_for(configs, currency.get("treeID"))
            if spent is not None:
                source = "nodes"
        if spent is not None:
            total += spent
        else:
            known = False
        by_tree.append({"treeID": currency.get("treeID"), "spent": spent, "source": source})
    spent_total = total if known else None
    earned = balance + spent_total if balance is not None and spent_total is not None else None
    return {
        "currencyID": first_currency.get("currencyID"), "balance": balance,
        "spent": spent_total, "earned": earned, "balanceSource": "client",
        "earnedSource": "derived", "spentByTree": by_tree,
    }


def expected_legacy(fx: dict, extra_ids: list) -> dict:
    globals_ = fx["globals"]
    traits = globals_.get("C_Traits")
    configs = []
    if isinstance(traits, dict) and all(
            method in traits for method in ("GetConfigInfo", "GetTreeNodes", "GetNodeInfo")):
        for config_id, type_name in find_configs(traits, enum_names(globals_), extra_ids):
            config = read_config(traits, config_id, type_name)
            if config is not None:
                configs.append(config)
    return {
        "source": "traits" if configs else "none", "configs": configs,
        "points": expected_rollup(configs),
    }


def rect_key(values) -> str:
    return "|".join(str(value) for value in values)


def expected_exploration(fx: dict) -> dict | None:
    globals_ = fx["globals"]
    api = globals_.get("C_MapExplorationInfo")
    responses = api.get("GetExploredMapTextures") if isinstance(api, dict) else None
    if not isinstance(responses, dict):
        return None
    overlay = fx.get("overlay") or {}
    zones = []
    for map_id in sorted(overlay, key=int):
        rows = overlay[map_id]
        all_areas, by_geom = set(), {}
        for row in rows:
            key = rect_key(num(row[field], f"overlay[{map_id}].{field}")
                           for field in ("w", "h", "x", "y"))
            by_geom[key] = row.get("areas") or []
            for index, area in enumerate(by_geom[key]):
                all_areas.add(num(area, f"overlay[{map_id}].areas[{index}]"))
        rects = responses.get(map_id) or []
        explored, unmatched = set(), 0
        for index, rect in enumerate(rects):
            key = rect_key(num(rect[field], f"GetExploredMapTextures[{map_id}][{index}].{field}")
                           for field in ("textureWidth", "textureHeight", "offsetX", "offsetY"))
            areas = by_geom.get(key)
            if areas is None:
                unmatched += 1
            else:
                explored.update(areas)
        zones.append({
            "uiMapID": int(map_id), "rectsTotal": len(rows), "rectsExplored": len(rects),
            "exploredAreas": sorted(explored), "missingAreas": sorted(all_areas - explored),
            "unmatched": unmatched,
        })
    resolution = num((fx.get("grid") or {}).get("resolution"), "grid.resolution")
    return {"zones": zones, "gridCalls": resolution * resolution * len(zones),
            "textureCalls": len(zones)}


def expected_from_fixture(fx: dict) -> dict:
    """Every value below comes from the fixture, never from the probe's output."""
    discovery = expected_discovery(fx)
    return {
        "case": fx["case"],
        "unitName": (fx["globals"].get("UnitName") or {}).get("returns"),
        "legacy": expected_legacy(fx, discovery["frameConfigIDs"]),
        "exploration": expected_exploration(fx),
        "discovery": discovery,
    }


# ------------------------------------------------------------------- comparison
def compare(expected, got, path: str, failures: list, checked: list) -> None:
    """Compare by field, naming every mismatch. A missing key reads as null."""
    checked.append(path)
    if isinstance(expected, dict):
        if not isinstance(got, dict):
            failures.append(f"{path}: expected object, got {got!r}")
            return
        for key in expected:
            compare(expected[key], got.get(key), f"{path}.{key}", failures, checked)
        for key in got:
            if key not in expected:
                failures.append(f"{path}.{key}: unexpected field {got[key]!r}")
    elif isinstance(expected, list):
        if not isinstance(got, list):
            failures.append(f"{path}: expected list, got {got!r}")
            return
        if len(got) != len(expected):
            failures.append(f"{path}: expected {len(expected)} entries, got {len(got)}")
        for index in range(min(len(expected), len(got))):
            compare(expected[index], got[index], f"{path}[{index}]", failures, checked)
    elif type(expected) is not type(got) or expected != got:
        failures.append(
            f"{path}: expected {expected!r} ({type(expected).__name__}), "
            f"got {got!r} ({type(got).__name__})"
        )


def resolve(obj, dotted: str):
    cur = obj
    for part in dotted.split("."):
        match = re.match(r"([^\[]+)(.*)", part)
        assert match is not None, f"bad absent-path segment {part!r}"
        key = match.group(1)
        if not isinstance(cur, dict) or key not in cur:
            return MISSING
        cur = cur[key]
        for index in re.findall(r"\[(\d+)\]", match.group(2)):
            if not isinstance(cur, list) or int(index) >= len(cur):
                return MISSING
            cur = cur[int(index)]
    return cur


def absent_not_zero(fx: dict, expected: dict, got: dict, failures: list) -> list:
    """An absent field must be absent or null; a 0 there is a fabricated value."""
    names = []
    for dotted in fx.get("absent_paths") or []:
        want, have = resolve(expected, dotted), resolve(got, dotted)
        if want not in (None, MISSING):
            failures.append(f"{dotted}: absent-path expectation is not null ({want!r})")
        elif have not in (None, MISSING):
            failures.append(f"{dotted}: absent-not-zero violated, got {have!r}")
        names.append(dotted)
    return names


# ------------------------------------------------------------------- case runner

# The probes are run in-game, where a mutating call would change the player's
# talents or points. The harness refuses a probe that mutates before it runs it:
# every C_Traits call in a probe must be a getter, and the same rule covers the
# frame calls the exploration probe makes.
MUTATORS = re.compile(
    r"\bC_Traits\s*\.\s*(?!Get|Is|Has|Are|Can)[A-Z]\w*"
    r"|\bC_MapExplorationInfo\s*\.\s*(?!Get|Is|Has|Are|Can)[A-Z]\w*"
    r"|\bSetCVar\s*\(|\bPickup\w*\s*\("
)


def read_only_findings(source: str, path: str) -> list[str]:
    return [f"{path}:{source.count(chr(10), 0, m.start()) + 1}: mutating call {m.group(0)!r}"
            for m in MUTATORS.finditer(source)]


def run_cases(fixtures_dir: Path, addon_dir: Path, cases=None) -> int:
    lua, description, refusals = lua_interpreter()
    print(f"LUA {description}")
    for refusal in refusals:
        if "not installed" not in refusal:
            print(f"LUA refused {refusal}")
    for rel in ADDON_FILES:
        if not (addon_dir / rel).is_file():
            raise HarnessError(f"addon file missing: {addon_dir / rel}")
    results = []
    failures = []
    for rel in PROBE_FILES:
        probe_path = fixtures_dir / rel
        if probe_path.is_file():
            for finding in read_only_findings(probe_path.read_text(encoding="utf-8"), rel):
                failures.append(finding)
                print(f"FAIL {finding}")
    for number, name in enumerate(cases or CASES, 1):
        fixture_path = fixtures_dir / name
        if not fixture_path.is_file():
            failures.append(f"fixture missing: {name}")
            print(f"FAIL fixture missing: {name}")
            print(f"CASE {number} {name} FAIL (fixture missing)")
            continue
        fx = json.loads(fixture_path.read_text(encoding="utf-8"))
        case = f"{number} {fx['case']}"
        try:
            got = run_probe(lua, fixture_path, fixtures_dir, addon_dir)
            expected = expected_from_fixture(fx)
            checked, case_failures = [], []
            compare(expected, got, "probe", case_failures, checked)
            absent = absent_not_zero(fx, expected, got, case_failures)
            if case_failures:
                for line in case_failures:
                    print(f"FAIL {case} {line}")
                failures.extend(f"{case}: {line}" for line in case_failures)
                print(f"CASE {number} {fx['case']} FAIL ({len(case_failures)} mismatches)")
            else:
                note = ", ".join(absent) if absent else "none"
                print(f"CASE {number} {fx['case']} PASS ({len(checked)} fields, absent-not-zero: {note})")
            results.append(got)
        except (HarnessError, KeyError, TypeError, ValueError) as exc:
            failures.append(f"{case}: {exc}")
            print(f"FAIL {case} {exc}")
            print(f"CASE {number} {fx.get('case', name)} FAIL")
    canonical = json.dumps(results, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    print(f"DIGEST {digest}")
    if failures:
        print(f"FAIL {len(CASES)} cases, {len(failures)} problem(s)")
        return 1
    print(f"PASS {len(results)} cases")
    return 0


# -------------------------------------------------------------------- self-test
SELF_TEST_DIR = Path(__file__).resolve().parent


def self_test() -> int:
    """Plant three defects in a throwaway copy; each must turn the harness red by name."""
    failures = []
    with tempfile.TemporaryDirectory(prefix="addon-harness-") as tmp:
        base = Path(tmp)
        testing = base / "testing"
        fixtures = testing / "fixtures" / "addon"
        fixtures.mkdir(parents=True)
        harness = testing / "addon_harness.py"
        shutil.copy2(SELF_TEST_DIR / "addon_harness.py", harness)
        for name in list(CASES) + ["probe.lua"]:
            shutil.copy2(DEFAULT_FIXTURES / name, fixtures / name)

        def fresh():
            """A clean copy of the harness + fixtures, in its own directory."""
            dst = Path(tempfile.mkdtemp(prefix="case-", dir=base))
            dst_testing = dst / "testing"
            (dst_testing / "fixtures" / "addon").mkdir(parents=True)
            shutil.copy2(harness, dst_testing / "addon_harness.py")
            for name in list(CASES) + ["probe.lua"]:
                shutil.copy2(fixtures / name, dst_testing / "fixtures" / "addon" / name)
            return dst_testing / "addon_harness.py", dst_testing / "fixtures" / "addon"

        def run(copy_harness, copy_fixtures):
            return subprocess.run(
                [sys.executable, str(copy_harness), "--addon-dir", str(DEFAULT_ADDON),
                 "--fixtures-dir", str(copy_fixtures)],
                capture_output=True, text=True, timeout=120,
            )

        def expect_caught(label, mutate, needle):
            copy_harness, copy_fixtures = fresh()
            mutate(copy_harness, copy_fixtures)
            done = run(copy_harness, copy_fixtures)
            output = done.stdout + done.stderr
            if done.returncode == 0:
                failures.append(f"self-test missed: {label} (harness stayed green)")
            elif needle not in output:
                failures.append(f"self-test missed: {label} (red without naming {needle!r})")
            else:
                print(f"ok   {label} -> red by name ({needle})")

        def wrong_expectation(h, f):
            # Plant a wrong Python expectation: earned = balance + spent + 1.
            text = h.read_text(encoding="utf-8")
            needle = "earned = balance + spent_total if balance is not None and spent_total is not None else None"
            if needle not in text:
                raise HarnessError("self-test: earned expectation line moved; canary is stale")
            h.write_text(text.replace(needle, needle.replace("balance + spent_total", "balance + spent_total + 1"), 1),
                         encoding="utf-8")

        def dropped_fixture(h, f):
            (f / CASES[2]).unlink()

        def string_where_number_required(h, f):
            path = f / CASES[0]
            fx = json.loads(path.read_text(encoding="utf-8"))
            currency = fx["globals"]["C_Traits"]["GetTreeCurrencyInfo"]["1187"][0]
            currency["quantity"] = "7"   # the stub now answers with a string
            path.write_text(json.dumps(fx, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        cases = [
            ("a wrong expectation", wrong_expectation, "probe.legacy.points.earned"),
            ("a dropped fixture", dropped_fixture, "fixture missing: " + CASES[2]),
            ("a stub answering with a string where a number is required",
             string_where_number_required, "C_Traits.GetTreeCurrencyInfo[1187][0].quantity"),
        ]
        for label, mutate, needle in cases:
            expect_caught(label, mutate, needle)

        clean_harness, clean_fixtures = fresh()
        clean = run(clean_harness, clean_fixtures)
        if clean.returncode != 0:
            failures.append("self-test: a clean copy fails the harness: " + (clean.stdout + clean.stderr).strip())

    if failures:
        for line in failures:
            print("FAIL", line, file=sys.stderr)
        return 1
    print(f"self-test: {len(cases)} planted defects caught, clean tree passes")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Notthott.bot Addon stubbed-client arithmetic harness")
    ap.add_argument("--self-test", action="store_true", help="plant defects and require each to fail")
    ap.add_argument("--header", action="store_true", help="print what this harness reads and refuses, then exit")
    ap.add_argument("--check-bindings", action="store_true", help="verify every path the header names exists")
    ap.add_argument("--replay", default=None, help="run one fixture file, the way a replay names its case")
    ap.add_argument("--fixtures-dir", default=str(DEFAULT_FIXTURES), help="override the fixture directory")
    ap.add_argument("--addon-dir", default=str(DEFAULT_ADDON), help="override the addon directory (read-only)")
    args = ap.parse_args()
    if args.check_bindings:
        root = Path(__file__).resolve().parent.parent
        missing = [p for p in ("testing/fixtures/addon",
                               "wow-character/router/notthott/Notthott/LegacyDiscovery.lua")
                   if not (root / p).exists()]
        if missing:
            print("FAIL bindings: " + ", ".join(missing))
            return 1
        print("PASS bindings: fixtures and addon sources resolve")
        return 0
    if args.header:
        import json as _json
        print(_json.dumps({
            "script": "testing/addon_harness.py",
            "content_checked_at": "2026-12-10",
            "source": "wow-character/router/notthott/Notthott/LegacyDiscovery.lua",
            "reads": {
                "fixtures": {"path": "testing/fixtures/addon/", "varies": False,
                             "why": "the stubbed C_Traits answers are the inputs"},
                "addon": {"path": "wow-character/router/notthott/Notthott/", "varies": False,
                          "why": "the real addon files are loaded, read-only"},
            },
            "writes": [],
        }, indent=2))
        return 0
    if args.self_test:
        return self_test()
    try:
        if args.replay:
            fixture = Path(args.replay)
            if not fixture.is_file():
                raise HarnessError(f"replay fixture missing: {fixture}")
            return run_cases(fixture.parent, Path(args.addon_dir), (fixture.name,))
        return run_cases(Path(args.fixtures_dir), Path(args.addon_dir))
    except (HarnessError, OSError) as exc:
        print(f"FAIL {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
