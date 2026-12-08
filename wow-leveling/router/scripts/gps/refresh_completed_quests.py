#!/usr/bin/env python3
"""Regenerate douglas-completed-quests.json from a fresh Notthott dump.

Schema matches the existing artifact:
  character, captured_from, completed_count, resolved, unresolved_ids, quests[]
  quests[]: {id, name, level, zone, route_note}
Resolution: id->title/level/zone_area from forever-db quest.jsonl; ids that
don't resolve (7xxxx-99xxxx Forever range) are listed in unresolved_ids.

Lives in wow-leveling because it builds the drafter's completed-quests input;
the quest pack it reads is this module's own polestar checkout.

`captured_from` names the input actually read: a capture taken before the
0.26 rename is still called HermesAddon.lua, and the artifact must not claim
otherwise. A bare JSON slice (an array of ids) is named as a slice.

Deterministic proof (t_ee7497ce): resolution is pure over (ids, quest pack),
so --self-test / --replay / --check-bindings exercise it hermetically. A Lua
dump still needs parse_dump.py from the host wow-forever skill on the normal
path and refuses by name when it is missing; the JSON-slice path needs only
the quest pack.

  python3 refresh_completed_quests.py <dump> <out>
  python3 refresh_completed_quests.py --self-test
  python3 refresh_completed_quests.py --replay testing/fixtures/refresh-completed-quests/expected.json
  python3 refresh_completed_quests.py --check-bindings
  python3 refresh_completed_quests.py --header
"""
import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Repo root: NOTTHOTT_HOME wins, else this file's tree
# (gps -> scripts -> router -> wow-leveling -> repo).
REPO_ROOT = Path(os.environ.get('NOTTHOTT_HOME') or Path(__file__).resolve().parents[4])
QUEST_JSONL = REPO_ROOT / 'wow-leveling/router/polestar/polestar/forever-db/data/quest.jsonl'

# parse_dump.py ships with the Hermes wow-forever skill, outside this repo.
PARSE_DUMP = Path(os.environ.get(
    'WOW_PARSE_DUMP',
    str(Path.home() / '.hermes/skills/wow-forever/addon/scripts/parse_dump.py')))

DUMP_CHARACTER = 'Douglas-6796'

SCHEMA = "refresh-completed-quests/1"
# Hand-check date of the committed replay fixture, not a clock read. The
# artifact carries no capture epoch (see header()), so its age stays
# unrecorded rather than invented.
CHECKED_AT = "2026-12-08T00:00:00Z"

BINDINGS = {
    "reads": {
        "dump_slice": {"kind": "source", "varies": True,
                       "why": "the completed-quest ids the dump slice carries"},
        "quest_pack": {"kind": "source", "varies": True,
                       "why": "quest.jsonl rows supplying title/level/zone_area per id"},
    },
    "writes": ["character", "captured_from", "completed_count", "resolved",
               "unresolved_ids", "quests"],
}
QUEST_FIELDS = ["id", "name", "level", "zone", "route_note"]


def captured_from_for(dump_file, is_json_slice):
    if is_json_slice:
        return 'completedQuests JSON slice'
    return f'{Path(dump_file).name} dump'


def load_quest_pack(path):
    pack = {}
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            entry = json.loads(line)
            pack[entry['id']] = entry
    return pack


def resolve_quests(ids, pack, captured_from, char=DUMP_CHARACTER):
    """Pure resolution: ids + quest pack -> the artifact document."""
    quests, unresolved = [], []
    for qid in ids:
        if qid in pack:
            entry = pack[qid]
            quests.append({
                'id': qid,
                'name': entry.get('title', f"Quest {qid}"),
                'level': entry.get('level', 0),
                'zone': entry.get('zone_area', 0),
                'route_note': ''
            })
        else:
            unresolved.append(qid)
    doc = {
        'character': char,
        'captured_from': captured_from,
        'completed_count': len(ids),
        'resolved': len(quests),
        'unresolved_ids': unresolved,
        'quests': quests,
    }
    if list(doc) != BINDINGS["writes"]:
        raise ValueError(f"document fields drifted from BINDINGS: {list(doc)}")
    for row in quests:
        if list(row) != QUEST_FIELDS:
            raise ValueError(f"quest row fields drifted from BINDINGS: {list(row)}")
    return doc


def ids_from_dump(dump_file):
    """(ids, is_json_slice) from a dump file: bare JSON array, or Lua via parse_dump."""
    with open(dump_file, encoding='utf-8') as handle:
        raw = handle.read().strip()
    if raw.startswith('['):
        return sorted(json.loads(raw)), True
    if not PARSE_DUMP.is_file():
        print(f"missing_dependency: parse_dump.py not at {PARSE_DUMP} (set WOW_PARSE_DUMP)",
              file=sys.stderr)
        sys.exit(3)
    out = subprocess.run(
        [sys.executable, str(PARSE_DUMP),
         dump_file, '--slice', 'completedQuests', '--character', DUMP_CHARACTER],
        capture_output=True, text=True)
    if out.returncode != 0:
        print(out.stderr); sys.exit(1)
    return sorted(json.loads(out.stdout)), False


def run(dump_file, out_file, quest_jsonl=None):
    pack_path = Path(quest_jsonl) if quest_jsonl else QUEST_JSONL
    if not pack_path.is_file():
        print(f"missing quest pack: {pack_path} (set NOTTHOTT_HOME)", file=sys.stderr)
        sys.exit(3)
    pack = load_quest_pack(pack_path)
    ids, is_json = ids_from_dump(dump_file)
    doc = resolve_quests(ids, pack, captured_from_for(dump_file, is_json))
    # newline='' so Windows does not translate \n to \r\n: the artifact is diffed
    # and hashed like every other committed JSON.
    with open(out_file, 'w', encoding='utf-8', newline='') as f:
        json.dump(doc, f, indent=1)
        f.write('\n')
    print(f"wrote {out_file}: {len(doc['quests'])} resolved, "
          f"{len(doc['unresolved_ids'])} unresolved, {len(ids)} total")
    return doc


def header():
    return {"header": {
        "source": ("completedQuests slice (Lua via parse_dump.py, or a bare JSON "
                   "array of ids) + wow-leveling/router/polestar/polestar/"
                   "forever-db/data/quest.jsonl"),
        "build": SCHEMA,
        "generated_at": CHECKED_AT,
        "content_checked_at": CHECKED_AT,
        "capture_age": "unrecorded",
        "age_basis": ("the artifact carries no capture epoch; captured_from names "
                      "the file read and nothing about when it was taken"),
        "bindings": {"reads": {k: v["varies"] for k, v in BINDINGS["reads"].items()},
                     "writes": list(BINDINGS["writes"])},
    }}


def _write_pack(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def self_test():
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        pack = root / "quest.jsonl"
        _write_pack(pack, [
            {"id": 5142, "title": "Test Quest", "level": 44, "zone_area": "Elwynn Forest"},
            {"id": 7, "title": "Other Quest", "level": 2, "zone_area": "Northshire Valley"},
        ])
        dump = root / "slice.json"
        dump.write_text("[999999, 5142]\n", encoding="utf-8")
        out = root / "out.json"
        # run() prints its wrote-line with the temp path in it; keep the
        # self-test's own output byte-identical across runs.
        with contextlib.redirect_stdout(io.StringIO()):
            doc = run(str(dump), str(out), quest_jsonl=pack)
        # Ids arrive unsorted in the slice and leave sorted; the unresolved id
        # is named, never dropped.
        assert doc["completed_count"] == 2 and doc["resolved"] == 1, doc
        assert doc["unresolved_ids"] == [999999], doc
        assert doc["quests"] == [{"id": 5142, "name": "Test Quest", "level": 44,
                                  "zone": "Elwynn Forest", "route_note": ""}], doc
        assert doc["captured_from"] == "completedQuests JSON slice", doc
        checks += 4
        # The written artifact is the document just returned, byte for byte.
        assert json.loads(out.read_text(encoding="utf-8")) == doc, "written artifact differs"
        checks += 1
        # Naming the file actually read: a pre-rename capture keeps its name.
        assert captured_from_for("Notthott.lua", False) == "Notthott.lua dump"
        assert captured_from_for("/x/HermesAddon.lua", False) == "HermesAddon.lua dump"
        checks += 2
        # Planted defect: retitle the quest in the pack. Resolution must move;
        # if the title were frozen in code the replay could not catch it.
        _write_pack(pack, [
            {"id": 5142, "title": "WRONG TITLE", "level": 44, "zone_area": "Elwynn Forest"},
        ])
        with contextlib.redirect_stdout(io.StringIO()):
            moved = run(str(dump), str(root / "out2.json"), quest_jsonl=pack)
        assert moved["quests"][0]["name"] == "WRONG TITLE", \
            "planted defect did not reach the answer (blinded resolution)"
        checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(quest-pack title corruption reached the answer)")
    return 0


def replay(path):
    try:
        exp = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"replay: cannot read expectation {path}: {exc}", file=sys.stderr)
        return 2
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    pack = {row["id"]: row for row in exp["quest_db"]}
    ids = sorted(exp["slice_ids"])
    captured = captured_from_for(exp.get("dump_name", "Notthott.lua"),
                                 exp.get("dump_kind") == "json")
    got = resolve_quests(ids, pack, captured)
    want = exp["expected_doc"]
    if got != want:
        print(f"replay: document differs:\n got {got}\nwant {want}", file=sys.stderr)
        return 1
    print(f"replay: PASS {len(want['quests'])} resolved + "
          f"{len(want['unresolved_ids'])} unresolved hand-checked row(s)")
    return 0


def check_bindings():
    pack = {5142: {"id": 5142, "title": "Test Quest", "level": 44,
                   "zone_area": "Elwynn Forest"}}
    base = resolve_quests([5142], pack, "Notthott.lua dump")
    moved_ids = resolve_quests([5142, 7], pack, "Notthott.lua dump")
    assert base != moved_ids, "dump_slice (source) is bound to a constant"
    retitled = {5142: {**pack[5142], "title": "Other Title"}}
    moved_pack = resolve_quests([5142], retitled, "Notthott.lua dump")
    assert base != moved_pack, "quest_pack (source) is bound to a constant"
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dump", nargs="?", help="Notthott.lua dump or completedQuests JSON slice")
    ap.add_argument("out", nargs="?", help="artifact path to write")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", metavar="EXPECTED",
                    help="compare resolution to a hand-checked expectation JSON")
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true", help="print the provenance header as JSON")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.replay:
        return replay(args.replay)
    if args.header:
        print(json.dumps(header(), sort_keys=True))
        return 0
    if not args.dump or not args.out:
        ap.error("DUMP and OUT are required")
    run(args.dump, args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
