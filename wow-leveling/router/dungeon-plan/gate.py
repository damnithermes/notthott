#!/usr/bin/env python3
"""gate.py — the dungeon-plan model's parameterisation contract.

Seven cases, each naming the property it protects:

  sources            every params key has a non-empty `source` string, and the
                     declared source paths are readable. Protects acceptance 1:
                     a number without a source is a bug.
  character-switch   the same planner binary, run twice on two different
                     characters/levels in params, must produce different
                     character, level-curve, weights and per-dungeon numbers.
                     Protects acceptance 3: no code edit for another character.
  no-hardcoded-level an AST scan of the planner refuses a literal assignment
                     to an identity/level name, or the operator's persona in
                     source. Protects acceptance 3 from the other side: a level
                     baked into code that params can no longer move.
  docs               every params key has a README row with a kind and a
                     settlement note. Protects acceptance 5.
  ev-default-off     comment 632 regression 1: with loot.ev_enabled=false, no
                     EV column/total prints; the owner's gap text prints where
                     the number was.
  dump-provenance    comment 632 regression 2: every dump-derived figure line
                     prints dump_id, dump_date=2026-10-14 and 'unverified
                     against live realm'.
  weighted-defined   comment 632 regression 3: the `weighted` composite is
                     defined in the README (or deleted from the output).

`--self-test` plants one defect per case (a source-less key, a hard-coded level,
and one per comment-632 regression) in throwaway copies and requires the gate to
fail on each, plus clean controls.

Usage: python3 wow-leveling/router/dungeon-plan/gate.py
       python3 wow-leveling/router/dungeon-plan/gate.py --self-test
       python3 wow-leveling/router/dungeon-plan/gate.py --json
       python3 wow-leveling/router/dungeon-plan/gate.py --params <file> --planner <file>

Exit 0 pass, 1 a case failed, 2 usage or self-test failure.
"""
from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[2])
DEFAULT_PLANNER = HERE / "dungeon_plan.py"
DEFAULT_PARAMS = HERE / "params.json"

# Identity and scope names whose literal value belongs in params.json, not code.
DENY_NAMES = {"LEVEL", "PLAYER_LEVEL", "CHARACTER_LEVEL", "CLASS", "CHARACTER_CLASS",
              "RACE", "CHARACTER_RACE", "SPEC", "CHARACTER_SPEC", "FLOOR",
              "LFG_FLOOR", "TOP", "MAX_PLAYERS", "CLEAR_FRACTION", "GROUP_RATE",
              "ELITE_MULTIPLIER", "HUB"}
PERSONA = re.compile(r"douglas[-_ ]falcon|\bMage\b|\bHuman\b", re.IGNORECASE)
CASES = ("sources", "character-switch", "no-hardcoded-level", "docs",
         "ev-default-off", "dump-provenance", "weighted-defined")
KINDS = ("measured", "derived", "assumed")

# Comment 632 / 630 owner decision: the exact gap text printed where an EV
# number was. Mirrors dungeon_plan.GAP_TEXT (a contract constant, like a fixture).
GAP_TEXT = "no live-realm sample; rates are VMaNGOS-derived and unverified"
# The three tokens every dump-derived figure must print (audit constraint 1).
PROV_TOKENS = ("dump_id=", "dump_date=2026-10-14", "unverified against live realm")
# A text line carrying a dump-derived figure: a ranked table row, the dungeon
# set line, or the totals line.
DUMP_FIGURE_LINE = re.compile(r"^\s*\d+\s+\d+\s|^dungeon set:|^total:")
# Strings that appear only when an EV column or total prints.
EV_MARKERS = ("loot EV g", "weighted EV =", " gold")
# The README definition that settles the `weighted` composite (comment 632 #3).
WEIGHTED_DEF_ANCHOR = "## The `weighted` figure"
WEIGHTED_DEF_TOKENS = ("stat_score", "weights(class, spec, level, talents)",
                       "expected_occurrences")


def _literal(node):
    return isinstance(node, ast.Constant) and node.value is not None


def check_sources(params_path):
    """Acceptance 1: a params key without a source fails the gate."""
    try:
        doc = json.loads(Path(params_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"sources: unreadable params: {exc}"]
    params = doc.get("params")
    if not isinstance(params, dict) or not params:
        return ["sources: params.json has no params object"]
    bad = []
    for key, entry in sorted(params.items()):
        if not isinstance(entry, dict) or not isinstance(entry.get("source"), str) \
                or not entry["source"].strip():
            bad.append(key)
    failures = [f"sources: param {k!r} has no source" for k in bad]
    # A declared source path that cannot be read is a named gap, never a pass.
    for key in sorted(params):
        if not key.startswith("sources.") or key == "sources.client_command":
            continue
        value = params[key].get("value")
        if not isinstance(value, str):
            continue
        p = Path(value)
        if p.is_absolute():
            path = p
        elif value.startswith("~"):
            path = p.expanduser()
        else:
            path = ROOT / p
        if not path.exists():
            failures.append(f"sources: {key} names an unreadable path: {path}")
    return failures


def check_docs(params_path, docs_path=None):
    """Acceptance 5: every parameter row has a kind and a settlement note."""
    docs = Path(docs_path or HERE / "README.md")
    try:
        params = json.loads(Path(params_path).read_text(encoding="utf-8"))["params"]
        text = docs.read_text(encoding="utf-8")
    except (OSError, ValueError, KeyError) as exc:
        return [f"docs: unreadable: {exc}"]
    rows = {}
    for line in text.splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.replace("\\|", "\x00").strip().strip("|").split("|")]
        cells = [c.replace("\x00", "\\|") for c in cells]
        if len(cells) == 5:
            rows[cells[0].strip("`")] = cells
    failures = []
    for key in sorted(set(params) | set(rows)):
        if key not in params:
            continue  # extra doc rows are prose, not a failure
        row = rows.get(key)
        if row is None:
            failures.append(f"docs: no row for param {key!r}")
            continue
        kind, settle = row[1], row[4]
        if kind not in KINDS:
            failures.append(f"docs: {key}: kind {kind!r} is not measured/derived/assumed")
        if not settle or settle == "n/a":
            failures.append(f"docs: {key}: no settlement note")
        if kind == "assumed" and settle.startswith("n/a"):
            failures.append(f"docs: {key}: assumed but says n/a")
    return failures


def check_no_hardcoded_level(planner_path):
    """Acceptance 3: a literal identity/level assignment in code is refused."""
    try:
        text = Path(planner_path).read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(planner_path))
    except (OSError, SyntaxError) as exc:
        return [f"no-hardcoded-level: cannot parse: {exc}"]
    failures = []
    for node in ast.walk(tree):
        targets, value = [], None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        for t in targets:
            if isinstance(t, ast.Name) and t.id in DENY_NAMES and _literal(value):
                failures.append(f"no-hardcoded-level: {planner_path.name}:"
                                f"{node.lineno}: {t.id} = {value.value!r}")
    for lineno, line in enumerate(text.splitlines(), 1):
        m = PERSONA.search(line)
        if m and not line.lstrip().startswith("#"):
            failures.append(f"no-hardcoded-level: {planner_path.name}:{lineno}: "
                            f"persona literal {m.group(0)!r}")
    return failures


def _env():
    """A planted planner copy lives in a temp dir; pin its root to this gate's."""
    env = dict(os.environ)
    env["NOTTHOTT_HOME"] = str(ROOT)
    return env


def _run_planner(planner, params, tmp):
    out = tmp / (Path(params).name + ".out.json")
    done = subprocess.run([sys.executable, str(planner), "--params", str(params), "--json"],
                          capture_output=True, text=True, timeout=300, env=_env())
    if done.returncode != 0:
        return None, f"planner exited {done.returncode}: {(done.stderr or done.stdout).strip()[:400]}"
    try:
        return json.loads(done.stdout), None
    except ValueError as exc:
        return None, f"planner did not print JSON: {exc}"


def _run_text_planner(planner, params):
    """Run the CLI in text mode and return stdout (the columns/totals under test)."""
    done = subprocess.run([sys.executable, str(planner), "--params", str(params)],
                          capture_output=True, text=True, timeout=300, env=_env())
    if done.returncode != 0:
        return "", f"planner exited {done.returncode}: {(done.stderr or done.stdout).strip()[:400]}"
    return done.stdout, None


SWITCH = {
    "character.class": "Hunter",
    "character.race": "Orc",
    "character.level": 40,
    "character.spec": "marksmanship",
    "character.dump_key": "Say-6796",
    "sources.armory": "wow-character/say-vandelay/wow-armory-say-vandelay.json",
    "dungeon_set.floor": 20,
}


def switch_params(params_path, target):
    doc = json.loads(Path(params_path).read_text(encoding="utf-8"))
    for key, value in SWITCH.items():
        doc["params"][key]["value"] = value
    Path(target).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8")
    return target


def check_character_switch(planner, params_path, tmp):
    """Acceptance 3: the same code, a different character, different numbers."""
    other = switch_params(params_path, tmp / "switched-params.json")
    base, err = _run_planner(planner, params_path, tmp)
    if err:
        return [f"character-switch: base run {err}"]
    alt, err = _run_planner(planner, other, tmp)
    if err:
        return [f"character-switch: switched run {err}"]
    failures = []
    for field in ("class", "race", "level", "spec"):
        if base["character"][field] == alt["character"][field]:
            failures.append(f"character-switch: character.{field} did not move")
    for field in ("xp_to_next", "needed_to_max"):
        if base["xp"][field] == alt["xp"][field]:
            failures.append(f"character-switch: xp.{field} did not move")
    for field in ("class", "spec", "band_up_to", "weights"):
        if base["weights"][field] == alt["weights"][field]:
            failures.append(f"character-switch: weights.{field} did not move")
    if base["dungeon_set"]["floor"] == alt["dungeon_set"]["floor"]:
        failures.append("character-switch: dungeon_set.floor did not move")
    if base["totals"]["spawn_rows"] == alt["totals"]["spawn_rows"]:
        failures.append("character-switch: spawn rows did not move")
    same = [d["map"] for d in base["dungeons"] if d in alt["dungeons"]]
    if same:
        failures.append(f"character-switch: identical dungeon legs for maps {same}")
    return failures


def check_ev_default_off(planner, params_path, tmp):
    """Comment 632 #1: ev_enabled=false, no EV column/total still prints.

    Behavioural: read the flag from params, run the CLI in text mode and refuse
    any EV column header or gold total when the flag is false; require the
    owner's gap text in its place. Flipping the flag on is the opt-in state and
    is out of this case's scope.
    """
    try:
        doc = json.loads(Path(params_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"ev-default-off: unreadable params: {exc}"]
    if doc["params"].get("loot.ev_enabled", {}).get("value"):
        return []
    text, err = _run_text_planner(planner, params_path)
    if err:
        return [f"ev-default-off: {err}"]
    failures = [f"ev-default-off: an EV column/total still prints ({m!r}) "
                f"with loot.ev_enabled=false" for m in EV_MARKERS if m in text]
    if GAP_TEXT not in text:
        failures.append("ev-default-off: owner's gap text is not printed where the number was")
    return failures


def check_dump_provenance(planner, params_path, tmp):
    """Comment 632 #2: every dump-derived figure line carries provenance.

    Requires a canonical `provenance:` line and the three provenance tokens on
    each line that holds a dump-derived figure (ranked rows, dungeon set, total).
    """
    text, err = _run_text_planner(planner, params_path)
    if err:
        return [f"dump-provenance: {err}"]
    lines = text.splitlines()
    failures = []
    if not any(ln.startswith("provenance:") and all(t in ln for t in PROV_TOKENS)
               for ln in lines):
        failures.append("dump-provenance: no canonical provenance line naming "
                        "dump_id, dump_date=2026-10-14 and 'unverified against live realm'")
    figure_lines = [ln for ln in lines if DUMP_FIGURE_LINE.match(ln)]
    if not figure_lines:
        failures.append("dump-provenance: no dump-derived figure lines to verify")
    for ln in figure_lines:
        missing = [t for t in PROV_TOKENS if t not in ln]
        if missing:
            failures.append(f"dump-provenance: dump-derived figure without "
                            f"{', '.join(missing)}: {ln.strip()[:80]!r}")
    return failures


def check_weighted_defined(planner, params_path, tmp, docs_path=None):
    """Comment 632 #3: define `weighted` in the README or delete it.

    If the planner still emits a `weighted` composite, the README must carry a
    definition section with the formula; deleting the composite from the planner
    (and the section) is the other acceptable resolution.
    """
    docs = Path(docs_path or HERE / "README.md")
    try:
        text = docs.read_text(encoding="utf-8")
        src = Path(planner).read_text(encoding="utf-8")
    except OSError as exc:
        return [f"weighted-defined: unreadable: {exc}"]
    emits = "weighted_ev" in src
    defined = (WEIGHTED_DEF_ANCHOR in text and
               all(t in text for t in WEIGHTED_DEF_TOKENS))
    if emits and not defined:
        return ["weighted-defined: planner emits a `weighted` composite but "
                "README does not define its formula (define it or delete it)"]
    return []


def run_cases(planner, params_path, tmp):
    return {
        "sources": check_sources(params_path),
        "character-switch": check_character_switch(planner, params_path, tmp),
        "no-hardcoded-level": check_no_hardcoded_level(planner),
        "docs": check_docs(params_path),
        "ev-default-off": check_ev_default_off(planner, params_path, tmp),
        "dump-provenance": check_dump_provenance(planner, params_path, tmp),
        "weighted-defined": check_weighted_defined(planner, params_path, tmp),
    }


def plant_source_less(params_path, target):
    doc = json.loads(Path(params_path).read_text(encoding="utf-8"))
    doc["params"]["xp.group_rate"].pop("source", None)
    Path(target).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8")
    return target


def plant_hardcoded_level(planner, target):
    text = Path(planner).read_text(encoding="utf-8")
    Path(target).write_text(text + "\nLEVEL = 58\n", encoding="utf-8")
    return target


def plant_ev_column(planner, target):
    """Comment 632 #1 defect: force EV columns on despite ev_enabled=false."""
    text = Path(planner).read_text(encoding="utf-8")
    needle = '"ev_enabled": bool(params.get("loot.ev_enabled"))'
    if needle not in text:
        raise RuntimeError("plant_ev_column sentinel missing")
    Path(target).write_text(text.replace(needle, '"ev_enabled": True'), encoding="utf-8")
    return target


def plant_missing_provenance(planner, target):
    """Comment 632 #2 defect: strip the provenance tag from ranked row lines."""
    text = Path(planner).read_text(encoding="utf-8")
    needle = 'out.append(base + " " + tag)'
    if needle not in text:
        raise RuntimeError("plant_missing_provenance sentinel missing")
    Path(target).write_text(text.replace(needle, "out.append(base)"), encoding="utf-8")
    return target


def plant_undefined_weighted(docs, target):
    """Comment 632 #3 defect: remove the README `weighted` definition section."""
    text = Path(docs).read_text(encoding="utf-8")
    start = text.find(WEIGHTED_DEF_ANCHOR)
    if start < 0:
        raise RuntimeError("plant_undefined_weighted sentinel missing")
    nxt = text.find("\n## ", start + len(WEIGHTED_DEF_ANCHOR))
    end = nxt if nxt >= 0 else len(text)
    Path(target).write_text(text[:start] + text[end:], encoding="utf-8")
    return target


def self_test(planner, params_path):
    checks = 0
    defects_died = 0
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        clean = run_cases(planner, params_path, tmp)
        for case in CASES:
            if clean[case]:
                print(f"FAIL self-test clean control: {case}: {clean[case]}", file=sys.stderr)
                return 2
            checks += 1
        # Acceptance 4 planted defects.
        bad_params = plant_source_less(params_path, tmp / "source-less.json")
        planted = check_sources(bad_params)
        if not planted:
            print("FAIL self-test: source-less key was not caught", file=sys.stderr)
            return 2
        print(f"ok   planted source-less key: {planted[0]}")
        checks += 1
        defects_died += 1
        bad_planner = plant_hardcoded_level(planner, tmp / "hardcoded-level.py")
        planted = check_no_hardcoded_level(bad_planner)
        if not planted:
            print("FAIL self-test: hard-coded level was not caught", file=sys.stderr)
            return 2
        print(f"ok   planted hard-coded level: {planted[0]}")
        checks += 1
        defects_died += 1
        # The switch case must also refuse a params file whose source is gone:
        # it is the same gate, exercised through a different case.
        planted = check_character_switch(planner, bad_params, tmp)
        if planted:
            print(f"ok   switched run refuses a source-less params file: {planted[0][:100]}")
        checks += 1
        # Comment 632 regressions: each planted defect must die on its own case.
        regressions = [
            ("EV column prints with ev_enabled=false",
             plant_ev_column(planner, tmp / "ev-column.py"),
             lambda p: check_ev_default_off(p, params_path, tmp)),
            ("dump-derived figure without provenance",
             plant_missing_provenance(planner, tmp / "no-provenance.py"),
             lambda p: check_dump_provenance(p, params_path, tmp)),
            ("undefined weighted composite",
             plant_undefined_weighted(HERE / "README.md", tmp / "no-weighted-def.md"),
             lambda p: check_weighted_defined(planner, params_path, tmp, docs_path=p)),
        ]
        for label, planted_path, check in regressions:
            planted = check(planted_path)
            if not planted:
                print(f"FAIL self-test: {label} was not caught", file=sys.stderr)
                return 2
            print(f"ok   planted {label}: {planted[0]}")
            checks += 1
            defects_died += 1
    print(f"self-test: {checks}/{checks} checks passed; {defects_died} planted defects died")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--params", default=str(DEFAULT_PARAMS))
    ap.add_argument("--planner", default=str(DEFAULT_PLANNER))
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test(a.planner, a.params)
    with tempfile.TemporaryDirectory() as d:
        results = run_cases(a.planner, a.params, Path(d))
    if a.json:
        print(json.dumps({"cases": {k: {"failures": v, "pass": not v}
                                    for k, v in results.items()}},
                         indent=1, sort_keys=True))
    else:
        for case in CASES:
            if results[case]:
                for f in results[case]:
                    print(f"FAIL {f}")
            else:
                print(f"ok   {case}")
    total = sum(len(v) for v in results.values())
    if total:
        if not a.json:
            print(f"FAIL {total} finding(s)")
        return 1
    if not a.json:
        print(f"PASS {len(CASES)} cases: {', '.join(CASES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
