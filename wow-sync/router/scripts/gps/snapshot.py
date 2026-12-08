#!/usr/bin/env python3
"""snapshot.py — one process, one parse, every section a HUD/planner turn needs.

A turn reads the dump several times (character, quests, dungeons, flightPaths,
xpGains, completedQuests), each as a fresh parse_dump.py subprocess — after the
parsed-JSON cache that is ~0.13s/slice but still a process spawn + tool round-trip
per slice. This collapses the read into ONE call: load the cached root once, then
emit the sections requested. Slices are byte-identical to parse_dump.py --slice
(they come from the same parser + cache), so downstream tools see no change.

Usage:
  snapshot.py [--dump PATH] [--character NAME] [--all] [--slices s1,s2] [--json]
    --dump      Notthott.lua path (default: scratch cache copy)
    --character character key or prefix (default: Douglas)
    --all       emit every captured section plus the completed-quests artifact
    --slices    comma list, e.g. "character,quests,dungeons,flightPaths,xpGains"
                (default: character,quests,dungeons,flightPaths,xpGains)
    --json      single JSON object {section: data, ..., 'completed': {...}}
    --no-cache  force a live Lua parse (bypass the parsed-JSON cache)
Emits section sizes to stdout in default mode; use --json for the full payload.
The normal-mode _meta carries load_ms, so normal output is a timing report as
well as data and is not byte-replayable; the proof document below excludes it.

Deterministic proof (t_ee7497ce): character resolution + slice selection are
pure over the parsed root, so --self-test / --replay / --check-bindings run
hermetically on a synthetic root. The Lua parse itself still comes from
parse_dump.py in the host wow-forever skill (WOW_PARSE_DUMP overrides its path);
when it is missing the normal path refuses by name (exit 2) instead of dying
at import, which is what an unconditional top-level import used to do.

  python3 snapshot.py --self-test
  python3 snapshot.py --replay testing/fixtures/snapshot/expected.json
  python3 snapshot.py --check-bindings
  python3 snapshot.py --header
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# parse_dump.py ships with the Hermes wow-forever skill, outside this repo; the
# override lets a machine put it elsewhere without editing the script. It is
# imported lazily inside load_root_for so the proof modes load without it.
PARSER_FILE = Path(os.path.expanduser(os.environ.get(
    'WOW_PARSE_DUMP',
    '~/.hermes/skills/wow-forever/addon/scripts/parse_dump.py')))
PARSER_DIR = str(PARSER_FILE.parent)

DUMP_DEFAULT = os.path.expanduser('~/.hermes/cache/scratch/hermesaddon/Notthott.lua')
# Character state lives in wow-character/<slug>/ (STATE-CONTRACT.md), resolved
# from NOTTHOTT_HOME or the tree (gps -> scripts -> router -> wow-sync -> repo).
REPO_ROOT = Path(os.environ.get('NOTTHOTT_HOME') or Path(__file__).resolve().parents[4])
COMPLETED_DEFAULT = str(REPO_ROOT / 'wow-character/douglas-falcon/douglas-completed-quests.json')
DEFAULT_SLICES = ['character', 'quests', 'dungeons', 'flightPaths', 'xpGains']
ALL_SECTIONS = ['questDb', 'recipes', 'professions', 'cooldowns', 'auctions', 'bags',
                'bank', 'mail', 'equipment', 'reputation']

SCHEMA = "snapshot/1"
# Hand-check date of the committed replay fixture, not a clock read. A real run
# reports the character's dumpedAt as capturedAt; --header reads no dump, so
# the capture age there is unrecorded rather than invented.
CHECKED_AT = "2026-12-08T00:00:00Z"

BINDINGS = {
    "reads": {
        "dump_root": {"kind": "source", "varies": True,
                      "why": "the parsed dump root whose characters/sections are selected from"},
        "character": {"kind": "request", "varies": True,
                      "why": "--character selects which character block the sections come from"},
        "slices": {"kind": "request", "varies": True,
                   "why": "--slices / --all select which sections are emitted"},
    },
    "writes": ["character", "capturedAt", "sections"],
}


class MissingParser(FileNotFoundError):
    pass


def load_root_for(path, use_cache=True):
    if not PARSER_FILE.is_file():
        raise MissingParser(f"parse_dump.py not at {PARSER_FILE} (host wow-forever skill)")
    if PARSER_DIR not in sys.path:
        sys.path.insert(0, PARSER_DIR)
    from parse_dump import load_root  # same parser + cache as parse_dump.py
    return load_root(Path(path), cache=use_cache)


def resolve_char(root, name):
    req = root.get('characters') if isinstance(root, dict) else None
    if not req:
        sys.exit('no characters in dump')
    if name in req:
        return name, req[name]
    hits = [k for k in req if name.lower() in k.lower()]
    if len(hits) == 1:
        return hits[0], req[hits[0]]
    if len(hits) > 1:
        sys.exit(f'character {name!r} ambiguous: {hits}')
    sys.exit(f'no character matching {name!r} (have: {list(req)})')


def select_sections(char, slices):
    """The sections actually present in the block, in request order."""
    return {s: char.get(s) for s in slices if char.get(s) is not None}


def document(root, character_name, slices):
    """Proof-mode document: resolved character + selected sections (no load_ms)."""
    key, char = resolve_char(root, character_name)
    doc = {"character": key,
           "capturedAt": char.get('dumpedAt'),
           "sections": select_sections(char, slices)}
    if list(doc) != BINDINGS["writes"]:
        raise ValueError(f"document fields drifted from BINDINGS: {list(doc)}")
    return doc


def header():
    return {"header": {
        "source": ("Notthott dump parsed by parse_dump.py load_root (host skill); "
                   "default dump ~/.hermes/cache/scratch/hermesaddon/Notthott.lua; "
                   "completed artifact wow-character/douglas-falcon/"
                   "douglas-completed-quests.json"),
        "build": SCHEMA,
        "generated_at": CHECKED_AT,
        "content_checked_at": CHECKED_AT,
        "capture_age": "unrecorded-without-a-dump",
        "age_basis": ("a real run's _meta capturedAt is the character block's "
                      "dumpedAt from the dump itself; --header reads no dump"),
        "bindings": {"reads": {k: v["varies"] for k, v in BINDINGS["reads"].items()},
                     "writes": list(BINDINGS["writes"])},
    }}


def _synthetic_root():
    return {"characters": {
        "Douglas-6796": {
            "dumpedAt": "2026-12-01T00:00:00Z",
            "character": {"name": "Douglas", "level": 50},
            "quests": [{"id": 5149}],
            "dungeons": [{"name": "Alcaz Prison"}],
            "xpGains": [100],
        },
        "Other-1111": {
            "dumpedAt": "2026-11-01T00:00:00Z",
            "character": {"name": "Other", "level": 12},
            "quests": [],
        },
    }}


def self_test():
    checks = 0
    root = _synthetic_root()
    doc = document(root, "Douglas", ["character", "quests", "dungeons"])
    assert doc["character"] == "Douglas-6796", doc
    assert doc["capturedAt"] == "2026-12-01T00:00:00Z", doc
    assert doc["sections"] == {
        "character": {"name": "Douglas", "level": 50},
        "quests": [{"id": 5149}],
        "dungeons": [{"name": "Alcaz Prison"}],
    }, doc
    checks += 3
    # A requested slice the block does not carry is omitted, never nulled in.
    doc2 = document(root, "Douglas", ["character", "flightPaths"])
    assert doc2["sections"] == {"character": {"name": "Douglas", "level": 50}}, doc2
    checks += 1
    # Planted defect: point the request at the other character. The sections
    # must move; if the character read were frozen the answer would not.
    other = document(root, "Other", ["character", "quests"])
    assert other["character"] == "Other-1111" and \
        other["sections"]["character"]["level"] == 12, other
    checks += 1
    # Ambiguous prefix still refuses by name (SystemExit carrying the hits).
    amb = {"characters": {"Douglas-6796": {}, "Douglas-0001": {}}}
    try:
        resolve_char(amb, "Douglas")
        raise AssertionError("ambiguous character prefix did not refuse")
    except SystemExit as exc:
        assert "ambiguous" in str(exc), exc
    checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(character request moved the sections)")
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
    slices = [s.strip() for s in exp["slices"].split(',') if s.strip()]
    got = document(exp["root"], exp["character"], slices)
    want = exp["expected_doc"]
    if got != want:
        print(f"replay: document differs:\n got {got}\nwant {want}", file=sys.stderr)
        return 1
    print(f"replay: PASS {len(want['sections'])} hand-checked section(s) "
          f"for {want['character']}")
    return 0


def check_bindings():
    root = _synthetic_root()
    base = document(root, "Douglas", ["character", "quests"])["sections"]
    # Sections payload only: capturedAt is provenance, not the answer.
    moved_character = document(root, "Other", ["character", "quests"])["sections"]
    assert base != moved_character, "character (request) is bound to a constant"
    moved_slices = document(root, "Douglas", ["character", "dungeons"])["sections"]
    assert base != moved_slices, "slices (request) is bound to a constant"
    bigger = _synthetic_root()
    bigger["characters"]["Douglas-6796"]["quests"] = [{"id": 1}, {"id": 2}]
    moved_root = document(bigger, "Douglas", ["character", "quests"])["sections"]
    assert base != moved_root, "dump_root (source) is bound to a constant"
    print("check-bindings: PASS 3 varying read(s) reach the answer")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dump', default=DUMP_DEFAULT)
    ap.add_argument('--character', default='Douglas')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--slices', default=','.join(DEFAULT_SLICES))
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--no-cache', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--replay', metavar='EXPECTED',
                    help='compare selection to a hand-checked expectation JSON (reads no dump)')
    ap.add_argument('--check-bindings', action='store_true')
    ap.add_argument('--header', action='store_true', help='print the provenance header as JSON')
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

    if not os.path.exists(args.dump):
        sys.exit(f'dump not found: {args.dump} (run wow-sync/router/scripts/fetch-notthott.sh first)')
    t0 = time.time()
    try:
        root = load_root_for(Path(args.dump), use_cache=not args.no_cache)
    except MissingParser as exc:
        print(f"snapshot: missing_dependency: {exc} (set WOW_PARSE_DUMP)", file=sys.stderr)
        return 2
    key, char = resolve_char(root, args.character)
    slices = DEFAULT_SLICES + ALL_SECTIONS if args.all else [s.strip() for s in args.slices.split(',') if s.strip()]
    out = select_sections(char, slices)
    # completed-quests artifact (separate file, built by refresh_completed_quests.py)
    if args.all:
        if os.path.exists(COMPLETED_DEFAULT):
            out['completed'] = json.load(open(COMPLETED_DEFAULT, encoding='utf-8'))
        else:
            # Name the tool, not a neighbour's path: a module reaches a neighbour
            # through its contract, never by embedding router/ paths.
            out['completed'] = {'note': f'missing {COMPLETED_DEFAULT}; run '
                                        f'refresh_completed_quests.py (leveling gps)'}
    out['_meta'] = {'character': key, 'capturedAt': char.get('dumpedAt'),
                    'load_ms': int((time.time() - t0) * 1000)}

    if args.json:
        print(json.dumps(out, default=str, ensure_ascii=False))
        return 0
    for s, v in out.items():
        if s == '_meta':
            continue
        if isinstance(v, dict):
            print(f"{s}: dict[{len(v)}] keys={sorted(v.keys())[:10]}")
        elif isinstance(v, list):
            print(f"{s}: list[{len(v)}]")
        else:
            print(f"{s}: {type(v).__name__}")
    print(f"_meta: {out['_meta']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
