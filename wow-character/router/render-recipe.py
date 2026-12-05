#!/usr/bin/env python3
"""Render the parameterized polestar+SPF recipe for a character.

Slots filled from wow-character/<char>/*armory*.json, *completed-quests*.json,
.lastsynced, .unresolved-quests (optional). The base-route level range is
derived from the character's level unless --level-range is given.

Usage: render-recipe.py <char> [--level-range L-L] [--template PATH] [--out PATH]
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "wow-character/router/templates/char-state-into-polestar-spf.md"


def level_range_for(level):
    """Pick the route band: 45+ runs to 60; otherwise decade bands."""
    try:
        level = int(level or 1)
    except (TypeError, ValueError):
        level = 1
    if level >= 45:
        return "45-60"
    band_low = (level // 10) * 10
    band_high = band_low + 10
    return f"{max(1, band_low)}-{band_high}"


def load_state(char):
    d = ROOT / "wow-character" / char
    armory = None
    quests = None
    if d.exists():
        for f in sorted(d.glob("*.json")):
            txt = f.read_text(encoding="utf-8")
            if "armory" in f.name and "completed-quests" not in f.name:
                armory = json.loads(txt)
            elif "completed-quests" in f.name or "questlog" in f.name or "quests" in f.name:
                quests = json.loads(txt)
    lastsynced = (d / ".lastsynced").read_text(encoding="utf-8").strip() if (d / ".lastsynced").exists() else None
    unresolved = []
    u = d / ".unresolved-quests"
    if u.exists():
        unresolved = [int(x) for x in u.read_text(encoding="utf-8").split()]
    return {"char": char, "armory": armory, "quests": quests,
            "lastsynced": lastsynced, "unresolved": unresolved}


def render(spec, level_range):
    tpl = pathlib.Path(spec.get("template") or TEMPLATE).read_text(encoding="utf-8")
    unresolved = spec["unresolved"] or []
    subs = {
        "{{char}}": spec["char"],
        "{{base_route_level_range}}": level_range,
        "{{quest_db_total}}": "589",
        "{{unresolved}}": ", ".join(str(x) for x in unresolved) if unresolved else "none yet",
    }
    for k, v in subs.items():
        tpl = tpl.replace(k, v)
    return tpl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("char")
    ap.add_argument("--level-range", help="base route band, e.g. 45-60 (default: from level)")
    ap.add_argument("--template")
    ap.add_argument("--out")
    args = ap.parse_args()

    spec = load_state(args.char)
    if not spec["armory"]:
        print(f"ERROR: no armory spec for {args.char}", file=sys.stderr)
        return 1
    spec["template"] = args.template
    level = (spec["armory"].get("identity") or {}).get("level")
    level_range = args.level_range or level_range_for(level)
    text = render(spec, level_range)
    out = pathlib.Path(args.out) if args.out else (
        ROOT / "wow-character" / args.char / "router" / "char-state-into-polestar-spf.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"rendered {out} from {args.char} (level range {level_range}, "
          f"lastsynced {spec['lastsynced']}, unresolved: {spec['unresolved'] or 'none'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
