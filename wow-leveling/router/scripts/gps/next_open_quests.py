#!/usr/bin/env python3
"""Genuinely-open quest report: the ONLY source of truth for 'what can I go do'.

Distinguishes a LEVEL-BAND (where the model thinks the player should be) from
OPEN QUEST WORK (quests in a guide that the player has NOT completed). The two
are routinely different — Searing Gorge was 'the 48 band' while all its
startable quests were already done.

Usage:  next_open_quests.py --level <current> [--char SLUG] [--faction NAME]
                            [--json] [--root DIR] [--self-test]
Reads:  wow-character/<slug>/<*>completed-quests.json (completed set, per
        wow-character/STATE-CONTRACT.md),
        polestar data/route-levels.json (the forward chain),
        polestar guides *.guide (per-guide quest IDs),
        polestar forever-db quest.jsonl (level / min_level / title).
Output: per guide in the forward chain, the quests NOT in the completed set,
        each with level/min_level/title, tagged STARTABLE when solo-able at the
        current level (elites and group steps are surfaced, not hidden).

No --char means the most-progressed state folder under wow-character/ (the
operator's main): the folder with the most completed quests, slug as tiebreak.

Route ONLY from this output. A guide with no STARTABLE quests is CLEARED — do
not send the player there; move to the next guide with work.

Exit codes
  0 report printed (possibly empty: a cleared chain is a valid answer)
  3 refused (no state folder, no route model, no quest DB; named reason, no traceback)
  2 usage error or failed self-test
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# The workspace root: an explicit override wins, else the tree this script
# lives in decides. The gps scripts sit one directory below char_guide.py, so
# the repo root is parents[4] (wow-leveling/router/scripts/gps/ <script>).
REPO = Path(__file__).resolve().parents[4]
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or REPO)
POLESTAR = ROOT / "wow-leveling/router/polestar/polestar"
CHARACTERS = ROOT / "wow-character"
FACTION = "Alliance"

# The build's zone list: area id -> name, used to resolve a zone name and to
# label a quest's grant zone. A build without it cannot answer a zone name, and
# says so by name rather than guessing.
ZONES_PATH = POLESTAR / "data" / "forever" / "zones.json"

# The committed slice of a route model, one guide and one state folder, so the
# gate runs on a clone with no vendored polestar checkout.
CANARY_HOME = REPO / "testing/fixtures/gps-canary"
CANARY_ROUTE = "forever/alliance/40-50/99-canary"

QUEST_LINE = re.compile(r"(?:accept|turnin|complete)\s+(\d+)")


class Refusal(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------- inputs

def load_routes(polestar, faction):
    """The faction's released route model, or a named refusal."""
    path = Path(polestar) / "data" / "route-levels.json"
    if not path.is_file():
        raise Refusal("no_route_levels",
                      f"no released route model at {path} "
                      "(fetch wow-leveling/router/polestar, or set NOTTHOTT_HOME)")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refusal("route_levels_corrupt", f"{path} is not JSON: {exc}")
    routes = (doc.get("routes") or {}).get(faction)
    if not isinstance(routes, dict) or not routes:
        raise Refusal("no_faction_routes", f"{path} carries no {faction} routes")
    return routes


def forward_chain(routes, level):
    """Guides whose [arrival, exit] bracket `level` onward, in order."""
    return [(key, se[0], se[1])
            for key, se in sorted(routes.items(), key=lambda kv: kv[1][0])
            if se[1] > level]


def load_completed(folder):
    """The completed id set for a state folder, read per STATE-CONTRACT.md."""
    folder = Path(folder)
    files = sorted(folder.glob("*-completed-quests.json"))
    if not files:
        raise Refusal("no_quest_state",
                      f"no completed-quests file in {folder} "
                      "(armory-only character: run --dump first)")
    if len(files) > 1:
        raise Refusal("quest_state_ambiguous",
                      f"{len(files)} completed-quests files: "
                      + ", ".join(p.name for p in files))
    marker = folder / ".quests-source"
    if marker.exists() and marker.read_text(encoding="utf-8").strip() == "armory":
        raise Refusal("no_quest_state", ".quests-source says armory, so there is no quest log")
    try:
        doc = json.loads(files[0].read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refusal("quest_state_corrupt", f"{files[0].name} is not JSON: {exc}")
    rows = doc.get("quests")
    if not isinstance(rows, list):
        raise Refusal("quest_state_shape", "completed-quests has no 'quests' list")
    ids = set()
    for row in rows:
        value = row.get("id") if isinstance(row, dict) else row
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise Refusal("quest_state_shape", f"quest row without a usable id: {row!r}")
        try:
            ids.add(int(value))
        except (TypeError, ValueError):
            raise Refusal("quest_state_shape", f"non-numeric quest id: {value!r}")
    return ids, files[0]


def pick_character(explicit):
    """(slug, folder, completed ids, quest file) for the named or main character."""
    if explicit:
        folder = CHARACTERS / explicit
        if not folder.is_dir():
            raise Refusal("no_state_folder", f"no character folder at {folder}")
        ids, quest_file = load_completed(folder)
        return explicit, folder, ids, quest_file

    candidates = []
    if CHARACTERS.is_dir():
        for folder in sorted(p for p in CHARACTERS.iterdir() if p.is_dir()):
            if not any(folder.glob("*-completed-quests.json")):
                continue
            try:
                ids, quest_file = load_completed(folder)
            except Refusal:
                continue
            candidates.append((len(ids), folder, ids, quest_file))
    if not candidates:
        raise Refusal("no_state_folder", f"no dump-backed character folder under {CHARACTERS}")
    count, folder, ids, quest_file = max(candidates, key=lambda c: (c[0], c[1].name))
    return folder.name, folder, ids, quest_file


def load_db(polestar):
    path = Path(polestar) / "forever-db/data/quest.jsonl"
    if not path.is_file():
        raise Refusal("no_quest_db", f"no quest DB at {path}")
    db = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row.get("id"), int):
            db[row["id"]] = row
    return db


def guide_quest_ids(guide_path):
    ids = set()
    for line in Path(guide_path).read_text(encoding="utf-8", errors="replace").splitlines():
        for m in QUEST_LINE.finditer(line):
            ids.add(int(m.group(1)))
    return ids


# ---------------------------------------------------------------- report

def load_zones(polestar):
    """The build's area id -> name map, or {} when the build carries none."""
    path = Path(polestar) / "data" / "forever" / "zones.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_zone_id(zones, zone):
    """A zone name or id -> area id, or a named refusal.

    The zone has to be a zone of this build. A name that is not in the build's
    zone list, or an id the list does not carry, is `unknown_zone`; the page
    prints that code, never an empty list that reads as "nothing to do".
    """
    if zone is None or str(zone).strip() == "":
        return None
    text = str(zone).strip()
    if text.isdigit():
        zone_id = int(text)
        if str(zone_id) in zones:
            return zone_id
        raise Refusal("unknown_zone", f"no zone with id {zone_id} in this build")
    for key, rec in zones.items():
        if str(rec.get("name") or "").casefold() == text.casefold():
            return int(rec["id"])
    raise Refusal("unknown_zone", f"no zone named {zone!r} in this build")


def build(level, faction, explicit_char, polestar, zone=None):
    routes = load_routes(polestar, faction)
    slug, folder, completed, quest_file = pick_character(explicit_char)
    db = load_db(polestar)
    zones = load_zones(polestar)
    zone_id = resolve_zone_id(zones, zone)

    guides, cleared, missing = [], [], []
    for key, arrival, exit_level in forward_chain(routes, level):
        path = Path(polestar) / "guides" / (key + ".guide")
        if not path.is_file():
            missing.append(key)
            continue
        ids = guide_quest_ids(path)
        open_ids = sorted(ids - completed)
        if not open_ids:
            cleared.append(key)
            continue
        rows = []
        for qid in open_ids:
            rec = db.get(qid) or {}
            if zone_id is not None and str(rec.get("zone_area")) != str(zone_id):
                continue
            q_level = rec.get("level") or 0
            min_level = rec.get("min_level") or 0
            # STARTABLE only when BOTH: it can be accepted (min_level <= current)
            # AND the quest's real level is within ~2 of the character's.
            # Keying off min_level alone is the bug that tagged a lv55 quest
            # STARTABLE at level 48.
            startable = min_level <= level and q_level <= level + 2
            zone_record = zones.get(str(rec.get("zone_area"))) if rec.get("zone_area") is not None else None
            rows.append({"id": qid, "title": rec.get("title") or "?", "level": q_level,
                         "startable": bool(startable),
                         "zone": (zone_record or {}).get("name")})
        if zone_id is not None and not rows:
            # The guide has no open work in the named zone; it is not part of
            # this answer.
            continue
        rows.sort(key=lambda r: (r["level"], r["id"]))
        guides.append({"guide": key, "arrival": arrival, "exit": exit_level,
                       "done": len(ids & completed), "total": len(ids), "open": rows})

    return {
        "tool": "next_open_quests v2",
        "as_of_level": level,
        "faction": faction,
        "character": slug,
        "quest_file": str(quest_file),
        "guides": guides,
        "cleared": cleared,
        "missing_guides": missing,
    }


def render(data):
    print(f"Open quest work for {data['character']} ({data['faction']}) at level "
          f"{data['as_of_level']}, from {Path(data['quest_file']).name}:")
    if not data["guides"]:
        print("  no open quests in the forward chain")
    for guide in data["guides"]:
        print(f"\n[{guide['guide']}]  ({guide['done']}/{guide['total']} done)"
              f"  arrive~{guide['arrival']}")
        for row in guide["open"]:
            tag = "STARTABLE" if row["startable"] else "above"
            print(f"  {row['id']:6} {row['title'][:48]:48} lv{row['level']}  {tag}")
    for key in data["missing_guides"]:
        print(f"  (no guide file for {key}; skipped)", file=sys.stderr)
    if data["cleared"]:
        print(f"\ncleared: {', '.join(data['cleared'])}")


# ---------------------------------------------------------------- self-test

def sandbox_run(home, *args):
    """Run this script with NOTTHOTT_HOME pinned at `home`."""
    env = dict(os.environ)
    env["NOTTHOTT_HOME"] = str(home)
    return subprocess.run([sys.executable, str(Path(__file__).resolve()), *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)


def as_json(proc):
    try:
        return json.loads(proc.stdout)
    except (json.JSONDecodeError, TypeError):
        return {}


def self_test():
    """Canaries for both resolutions: route model and character state.

    The gate this guards is `next_open_quests --level 48` exiting 0 with at
    least one guide reported. A gate that cannot go red is decoration, so the
    canaries plant the two defects the old script carried: a missing state
    folder (must refuse by name, not raise FileNotFoundError on an invented
    data/ path) and a state folder with every guide quest done (the report
    must come back empty).
    """
    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    if not CANARY_HOME.is_dir():
        print(f"  FAIL committed canary home missing: {CANARY_HOME}")
        print("self-test FAILED: 1")
        return 2

    # -- the gate itself, against the committed fixture pack
    proc = sandbox_run(CANARY_HOME, "--level", "48", "--json")
    data = as_json(proc)
    check("canary home reports at level 48", proc.returncode == 0 and bool(data),
          f"exit {proc.returncode}: {proc.stderr.strip()[:200]}")
    guides = data.get("guides") or []
    check("canary home reports one guide", [g.get("guide") for g in guides] == [CANARY_ROUTE],
          str([g.get("guide") for g in guides])[:200])
    open_ids = [row.get("id") for g in guides for row in (g.get("open") or [])]
    check("canary guide keeps its open, startable quests", open_ids == [900001, 900002],
          str(open_ids))
    check("canary guide counts the completed quest", guides and guides[0].get("done") == 1,
          str(guides[0].get("done") if guides else None))

    # -- planted defect 1: the state folder is gone
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        shutil.copytree(CANARY_HOME, home)
        shutil.rmtree(home / "wow-character/canary")
        proc = sandbox_run(home, "--level", "48", "--json")
        data = as_json(proc)
        check("missing state folder refuses by name",
              proc.returncode == 3 and data.get("refused") == "no_state_folder",
              f"exit {proc.returncode} refused={data.get('refused')!r}")
        check("missing state folder is not a traceback",
              "Traceback" not in proc.stderr, proc.stderr.strip()[:200])

    # -- planted defect 2: every guide quest is already done
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        shutil.copytree(CANARY_HOME, home)
        quest_file = home / "wow-character/canary/canary-completed-quests.json"
        quest_file.write_text(
            json.dumps({"character": "Canary", "quests": [{"id": 900001},
                                                          {"id": 900002},
                                                          {"id": 900003}]}),
            encoding="utf-8", newline="")
        proc = sandbox_run(home, "--level", "48", "--json")
        data = as_json(proc)
        check("fully cleared chain reports no guides",
              proc.returncode == 0 and data.get("guides") == [],
              f"exit {proc.returncode} guides={data.get('guides')!r}")
        check("fully cleared chain names the cleared guide",
              data.get("cleared") == [CANARY_ROUTE], str(data.get("cleared")))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "next_open_quests").splitlines()[0])
    ap.add_argument("--level", type=int, help="current character level")
    ap.add_argument("--char", help="character slug under wow-character/ "
                                   "(default: the most-progressed state folder)")
    ap.add_argument("--zone", help="only open quests granted in this zone "
                                   "(name or area id); a zone the build does "
                                   "not carry is a named refusal")
    ap.add_argument("--faction", default=FACTION, choices=("Alliance", "Horde"))
    ap.add_argument("--json", action="store_true", help="machine output")
    ap.add_argument("--root", help="polestar checkout override")
    ap.add_argument("--self-test", action="store_true", help="run the resolution canaries")
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.level is None:
        ap.error("--level is required")

    try:
        data = build(a.level, a.faction, a.char, Path(a.root) if a.root else POLESTAR,
                 a.zone)
    except Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3

    if a.json:
        print(json.dumps(data, indent=2))
    else:
        render(data)
    return 0


if __name__ == '__main__':
    sys.exit(main())
