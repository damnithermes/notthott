#!/usr/bin/env python3
"""build_spawn_data.py — the addon's spawn pin data, from the world dump.

The addon draws an NPC's recorded spawn points on the client's own world map.
The client never names a spawn, so the points come from the server's world
dump (`docs/data-precedence.md` tier 2) and the map each point belongs to comes
from the client's own `UiMapAssignment` table (tier 1). Nothing but numbers is
written: no map art, no cropped screenshot, no traced outline.

What is written, and why it is a string instead of a table
----------------------------------------------------------
`spawns[npcID][uiMapID]` is a string of four-decimal integers, `u,v,u,v`.
A Lua table of 65,000 `{u, v}` pairs costs about 4 MB in the client and parses
on every load; a string costs the bytes below and is read only for the NPC a
player actually asks about.

`u` and `v` are fractions of the `uiMapID` map, `v` measured from the top, so
`(0, 0)` is the map's north-west corner. They are the values the client itself
computes from `UiMapAssignment`: the row for a zone says which world rectangle
its picture covers.

Which map a point is keyed to
-----------------------------
The smallest rect that contains it, so a point inside Orgrimmar is keyed to
Orgrimmar and not to Durotar. That is a frame choice only — the point's
position on any ancestor map is exact either way, because every rect here is
in the same world space. Zone *labels* are never derived from a rect: the
bounding boxes overlap and disagree with the knowledge base 30% of the time, so
the label is the knowledge base's `npcs.zone`, copied verbatim.

A spawn on a map the world map does not draw (the instance interiors) gets no
pin. It is counted, never guessed at a zone centroid.

    python3 wow-character/router/build_spawn_data.py            # write the file
    python3 wow-character/router/build_spawn_data.py --check    # counts only
    python3 wow-character/router/build_spawn_data.py --verify   # read it back

The dump is pinned by sha256; a dump with a different hash is refused by name
rather than silently producing a different set of pins. The client tables and
the knowledge base (for the zone labels) are not in a worktree, so run it with
`NOTTHOTT_HOME=/path/to/notthott`; without them it refuses instead of writing a
file with no labels.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADDON = ROOT / "wow-character" / "router" / "hermes-addon" / "HermesAddon"
OUT = ADDON / "SpawnData.lua"

DUMP_NAME = "TDB_full_world_forever_2026_10_14.sql"
DUMP_SHA256 = "3357f62451dcdef27123243c83c76a1a2e3251cf730aea01abf2f7f3d776d341"
BUILD = "1.60.1.71139"

# The world dump's `creature` INSERT prefix and the column positions this reads.
# CREATE TABLE `creature`: guid,id,map,zoneId,areaId,...,position_x,y,z,orientation.
PREFIX = "INSERT INTO `creature` VALUES "
COL_ID, COL_MAP, COL_X, COL_Y = 1, 2, 12, 13

SCALE = 9999  # four decimals of a map; a zone map of ~2,000 yards resolves to a fifth of a yard


def home_root() -> Path:
    return Path(os.environ.get("NOTTHOTT_HOME") or ROOT)


def dump_path(cli: str | None) -> Path:
    if cli:
        return Path(cli).expanduser()
    env = os.environ.get("WOW_TDB_DUMP")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".hermes" / "cache" / "scratch" / "tdb" / DUMP_NAME


def client_tables(cli: str | None) -> Path:
    if cli:
        return Path(cli).expanduser()
    root = home_root() / "wow-sync" / "databases" / "polestar" / "data" / "sources" / "client-tables"
    return root / BUILD


def kb_path(cli: str | None = None) -> Path:
    """The knowledge base, following NOTTHOTT_HOME like the client tables.

    A worktree has neither, so the caller names the live checkout with
    NOTTHOTT_HOME; defaulting to the script's own tree would otherwise read no
    zone text and write a file with no labels at all.
    """
    if cli:
        return Path(cli).expanduser()
    return home_root() / "wow-sync" / "databases" / "recipes" / "wow-forever-db" / "wow_forever.db"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ the dump

def parse_values(s: str):
    """Rows out of a MySQL `VALUES (...),(...)` tail, quoted commas included."""
    row, field, in_quote, esc = [], [], False, False
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if in_quote:
            if esc:
                field.append(c)
                esc = False
            elif c == "\\":
                esc = True
            elif c == "'":
                if i + 1 < n and s[i + 1] == "'":
                    field.append("'")
                    i += 1
                else:
                    in_quote = False
            else:
                field.append(c)
        elif c == "'":
            in_quote = True
        elif c == "(":
            row, field = [], []
        elif c in ",)" and row is not None:
            row.append("".join(field))
            field = []
            if c == ")":
                yield row
                row = None
        elif row is not None:
            field.append(c)
        i += 1


def read_spawns(dump: Path):
    """[(creatureID, mapID, x, y)] — the whole spawn table, streamed."""
    out = []
    with dump.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.startswith(PREFIX):
                continue
            for row in parse_values(line[len(PREFIX):]):
                try:
                    out.append((int(row[COL_ID]), int(row[COL_MAP]),
                                float(row[COL_X]), float(row[COL_Y])))
                except (ValueError, IndexError):
                    continue
    return out


# ------------------------------------------------------------ the map frames

def read_uimap(tables: Path):
    """(name, parent, type, system) by UiMapID, and the assignment rows by map."""
    names = {}
    with (tables / "UiMap.csv").open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            names[int(r["ID"])] = (r["Name_lang"], int(r["ParentUiMapID"]),
                                   int(r["Type"]), int(r["System"]))
    frames = defaultdict(list)
    with (tables / "UiMapAssignment.csv").open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ui = (float(r["UiMin_0"]), float(r["UiMin_1"]),
                  float(r["UiMax_0"]), float(r["UiMax_1"]))
            # Only a row whose picture covers its whole map can key a point:
            # the world-map rows are placements of a continent on Azeroth.
            if ui != (0.0, 0.0, 1.0, 1.0):
                continue
            frames[int(r["MapID"])].append({
                "uimap": int(r["UiMapID"]),
                "reg": (float(r["Region_0"]), float(r["Region_1"]),
                        float(r["Region_3"]), float(r["Region_4"])),
            })
    return names, frames


def frame_of(frames, map_id, x, y):
    """The smallest rect on this map that holds the point, or None."""
    best = None
    for f in frames.get(map_id, ()):
        x0, y0, x1, y1 = f["reg"]
        if x0 <= x <= x1 and y0 <= y <= y1:
            area = (x1 - x0) * (y1 - y0)
            if best is None or area < best[0]:
                best = (area, f)
    return best[1] if best else None


def project(frame, x, y):
    """World point to (u, v) on the frame's map, v from the top, or None outside.

    The axes are transposed: on this client a zone's picture runs world *y* left to
    right and world *x* top to bottom, so `u` comes from y and `v` from x. The
    vendored polestar clone reads the same table the same way
    (`wow-leveling/router/polestar/tools/lib/travel/geo.js`:
    `x% = (wy - left) / (right - left)`, `y% = (wx - top) / (bottom - top)`, with
    left = max y and top = max x). A point inside Orgrimmar comes out near the top
    of Durotar, which is where Orgrimmar is.
    """
    x0, y0, x1, y1 = frame["reg"]
    if x1 == x0 or y1 == y0:
        return None
    u = (y1 - y) / (y1 - y0)
    v = (x1 - x) / (x1 - x0)
    if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
        return None
    return round(u * SCALE), round(v * SCALE)


# ------------------------------------------------------------------ the KB

def read_zone_text(kb: Path):
    if not kb.is_file():
        return {}
    con = sqlite3.connect(f"file:{kb}?mode=ro", uri=True)
    try:
        return {row[0]: row[1] for row in con.execute("select id, zone from npcs")
                if row[1]}
    finally:
        con.close()


# ------------------------------------------------------------------ emit

def lua_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build(dump: Path, tables: Path, kb: Path):
    spawns = read_spawns(dump)
    names, frames = read_uimap(tables)
    zone_text = read_zone_text(kb)

    points = defaultdict(lambda: defaultdict(set))   # npc -> uimap -> {(u, v)}
    outside, frameless = 0, 0
    for npc, map_id, x, y in spawns:
        frame = frame_of(frames, map_id, x, y)
        if frame is None:
            frameless += 1
            continue
        uv = project(frame, x, y)
        if uv is None:
            outside += 1
            continue
        points[npc][frame["uimap"]].add(uv)

    families = sum(len(v) for v in points.values())
    emitted = sum(len(s) for v in points.values() for s in v.values())
    return {
        "spawns": spawns,
        "names": names,
        "points": points,
        "zone_text": zone_text,
        "stats": {
            "spawn_rows": len(spawns),
            "creature_ids": len({s[0] for s in spawns}),
            "spawn_maps": len({s[1] for s in spawns}),
            "framed_points": emitted,
            "frameless_rows": frameless,
            "outside_frame_rows": outside,
            "npcs_with_pins": len(points),
            "npcs_multi_map": sum(1 for v in points.values() if len(v) > 1),
            "families": families,
        },
    }


def render(data) -> str:
    stats = data["stats"]
    digest = data["digest"]
    zones = sorted({data["zone_text"].get(npc) for npc in data["points"]} - {None})
    zone_index = {name: i for i, name in enumerate(zones, start=1)}
    lines = [
        "-- SPDX-License-Identifier: GPL-3.0-or-later",
        "-- Copyright (C) 2026 Piekasz (GitHub: Piekario). Author attribution must be kept: see NOTICE.",
        "",
        "-- SpawnData: where each NPC has been recorded standing, as fractions of the client's own map.",
        "--",
        "-- GENERATED by wow-character/router/build_spawn_data.py from the pinned world dump",
        f"-- {DUMP_NAME} (sha256 {digest['dump']})",
        f"-- and the client's UiMap/UiMapAssignment tables of build {BUILD}",
        f"-- (sha256 {digest['uimap']} and {digest['assignment']}). Do not edit by hand.",
        "--",
        "-- `points[npcID][uiMapID]` is run after run of four digits: u then v, each in 1/9999 of that",
        "-- map, v measured from the top, so 00000000 is the north-west corner. Eight characters a",
        "-- point, no delimiters: a table of pairs would cost four times the memory in the client.",
        "--",
        "-- `zone[npcID]` indexes `zones`, which holds the knowledge base's zone text for the NPC,",
        "-- copied as written. A map rect cannot name a zone (the rects overlap and disagree with the",
        "-- knowledge base 30% of the time), so the rect only picks the frame the point is keyed to.",
        "--",
        f"-- {stats['spawn_rows']} spawn rows, {stats['creature_ids']} creature ids, {stats['spawn_maps']} maps.",
        f"-- {stats['framed_points']} points on a map the world map draws, {stats['npcs_with_pins']} NPCs.",
        f"-- {stats['frameless_rows']} rows on instance maps (no map frame) and",
        f"-- {stats['outside_frame_rows']} outside every frame get no pin.",
        "",
        "local _, ns = ...",
        "",
        "ns.SpawnData = {",
        "    meta = {",
        f"        source = {lua_string(DUMP_NAME)},",
        f"        sourceSha256 = {lua_string(digest['dump'])},",
        f"        clientBuild = {lua_string(BUILD)},",
        f"        rows = {stats['spawn_rows']},",
        f"        points = {stats['framed_points']},",
        "    },",
        "    points = {",
    ]
    for npc in sorted(data["points"]):
        by_map = data["points"][npc]
        parts = []
        for ui in sorted(by_map):
            packed = "".join(f"{u:04d}{v:04d}" for u, v in sorted(by_map[ui]))
            parts.append(f"[{ui}]={lua_string(packed)}")
        lines.append(f"        [{npc}]={{ {', '.join(parts)} }},")
    lines.append("    },")
    lines.append("    zones = {")
    for name in zones:
        lines.append(f"        {lua_string(name)},")
    lines.append("    },")
    lines.append("    zone = {")
    for npc in sorted(data["points"]):
        index = zone_index.get(data["zone_text"].get(npc))
        if index:
            lines.append(f"        [{npc}]={index},")
    lines.append("    },")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def write(dump: Path, tables: Path, kb: Path, out: Path) -> dict:
    data = build(dump, tables, kb)
    data["digest"] = {
        "dump": sha256_of(dump),
        "uimap": sha256_of(tables / "UiMap.csv"),
        "assignment": sha256_of(tables / "UiMapAssignment.csv"),
    }
    text = render(data)
    out.write_text(text, encoding="utf-8")
    data["bytes"] = len(text.encode("utf-8"))
    return data


# ---------------------------------------------------------------- read back

PAIR = re.compile(r"^\[\d+\]=\{")
ROW = re.compile(r"^\s*\[(\d+)\]=\{(.*)\},$")
FIELD = re.compile(r'\[(\d+)\]="([^"]*)"')


def read_packed(out: Path):
    """(npc -> uimap -> [(u, v)]) read from the written file, plus the zone dictionary."""
    points, zones, zone_of = {}, [], {}
    text = out.read_text(encoding="utf-8")
    for line in text.splitlines():
        m = ROW.match(line)
        if m:
            npc = int(m.group(1))
            for ui, packed in FIELD.findall(m.group(2)):
                points.setdefault(npc, {})[int(ui)] = packed
            continue
        z = ZONE_LINE.match(line)
        if z:
            zones.append(z.group(1))
            continue
        n = ZONE_ROW.match(line)
        if n:
            zone_of[int(n.group(1))] = int(n.group(2))
    return points, zones, zone_of


ZONE_LINE = re.compile(r'^\s{8}"((?:[^"\\]|\\.)*)",$')
ZONE_ROW = re.compile(r"^\s{8}\[(\d+)\]=(\d+),$")


def verify(out: Path, data) -> list[str]:
    """Read the written file as data and hold every family against the extract."""
    if not out.is_file():
        return [f"missing data file: {out}"]
    text = out.read_text(encoding="utf-8")
    fails = []
    if "ns.SpawnData = {" not in text:
        fails.append("file does not assign ns.SpawnData")
    written, zones, zone_of = read_packed(out)

    if set(written) != set(data["points"]):
        missing = len(set(data["points"]) - set(written))
        extra = len(set(written) - set(data["points"]))
        fails.append(f"NPC set differs from the extract: {missing} missing, {extra} extra")
    total = 0
    for npc, by_map in data["points"].items():
        got = written.get(npc, {})
        if set(got) != set(by_map):
            fails.append(f"npc {npc}: maps {sorted(got)} in the file, {sorted(by_map)} in the extract")
            continue
        for ui, want in by_map.items():
            packed = got[ui]
            if len(packed) % 8:
                fails.append(f"npc {npc} map {ui}: {len(packed)} characters is not a run of 8")
                continue
            pairs = [(int(packed[i:i + 4]), int(packed[i + 4:i + 8]))
                     for i in range(0, len(packed), 8)]
            total += len(pairs)
            if len(pairs) != len(want):
                fails.append(f"npc {npc} map {ui}: {len(pairs)} points in the file, {len(want)} in the extract")
            for u, v in pairs:
                if not (0 <= u <= SCALE and 0 <= v <= SCALE):
                    fails.append(f"npc {npc} map {ui}: ({u}, {v}) outside 0..{SCALE}")
                    break
    if total != data["stats"]["framed_points"]:
        fails.append(f"file holds {total} points, the extract framed {data['stats']['framed_points']}")

    # The zone label is the knowledge base's text, never a map name.
    for npc in data["points"]:
        want = data["zone_text"].get(npc)
        index = zone_of.get(npc)
        got = zones[index - 1] if index and 0 < index <= len(zones) else None
        if got != want:
            fails.append(f"npc {npc}: zone label {got!r} in the file, {want!r} in the knowledge base")
            break
    return fails


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--dump", help="the world dump (default: $WOW_TDB_DUMP, else the pinned scratch copy)")
    ap.add_argument("--client-tables", help=f"exported client tables (default: build {BUILD})")
    ap.add_argument("--kb", help="the knowledge base (default: the wow-forever-db checkout)")
    ap.add_argument("--out", help=f"the Lua data file (default: {OUT.name} beside the addon)")
    ap.add_argument("--check", action="store_true", help="report the counts, write nothing")
    ap.add_argument("--verify", action="store_true", help="read the written file back and check it")
    args = ap.parse_args(argv)

    dump = dump_path(args.dump)
    if not dump.is_file():
        print(f"refused: missing_dump {dump} (pinned {DUMP_NAME})", file=sys.stderr)
        return 2
    digest = sha256_of(dump)
    if digest != DUMP_SHA256:
        print(f"refused: dump_sha_mismatch {dump}\n  expected {DUMP_SHA256}\n  found    {digest}",
              file=sys.stderr)
        return 2
    tables = client_tables(args.client_tables)
    for needed in ("UiMap.csv", "UiMapAssignment.csv"):
        if not (tables / needed).is_file():
            print(f"refused: missing_client_tables {tables / needed}\n"
                  f"  export it with: forge gamedata export --table {needed[:-4]} --out {tables / needed}",
                  file=sys.stderr)
            return 2

    kb = kb_path(args.kb)
    if not kb.is_file():
        print(f"refused: missing_kb {kb}\n"
              f"  the zone label is the knowledge base's text, so a build without it\n"
              f"  would write pins with no label; set NOTTHOTT_HOME to the checkout",
              file=sys.stderr)
        return 2
    out = Path(args.out).expanduser() if args.out else OUT

    if args.check:
        data = build(dump, tables, kb)
        for key, value in data["stats"].items():
            print(f"{key}: {value}")
        return 0

    if args.verify:
        data = build(dump, tables, kb)
        fails = verify(out, data)
        for line in fails:
            print(f"FAIL {line}")
        print("verify: FAIL" if fails else f"verify: {out.name} matches the extract")
        return 1 if fails else 0

    data = write(dump, tables, kb, out)
    fails = verify(out, data)
    for line in fails:
        print(f"FAIL {line}")
    if fails:
        return 1
    per_point = data["bytes"] / max(1, data["stats"]["framed_points"])
    print(f"wrote {out.relative_to(ROOT)}: {data['bytes']:,} bytes, "
          f"{data['stats']['framed_points']:,} points, {data['stats']['npcs_with_pins']:,} NPCs "
          f"({per_point:.1f} bytes a point)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
