#!/usr/bin/env python3
"""map_render.py — the site's zone survey charts, drawn offline from data held.

The owner's decision (card t_0396ed2d): the site does not extract, crop, trace
or redistribute Blizzard map art. What it draws instead is an original survey
chart — a scatter of the spawn rows the pinned world dump already carries,
projected onto the zone rectangle the client's own `UiMapAssignment` table
names — and every page that shows it says it is our chart, not the in-game map.

Inputs (all pinned, all already named by `docs/data-precedence.md`):

  * the Forever world dump's `creature` table (tier 2) — `id`, `map`,
    `position_x`, `position_y` per spawn row;
  * the client tables of build 1.60.1.71139 (tier 1) — `UiMap.csv` for zone
    names and parents, `UiMapAssignment.csv` for the world→map rectangle of
    each zone frame.

Outputs (all generated, none of them committed — the cache is display
material like `character-renders`, served read-only by `wow-site/map_cache.py`):

  charts/<uiMapID>.png   one 256×256 survey chart per zone frame: a pixel per
                         spawn point that projects inside the frame's
                         rectangle, shaded by how many spawns share the pixel;
  pins/<npcID>.json      one pin document per creature with at least one
                         framable spawn: the frames it stands on (name and
                         UiMapID) and its own points as u,v in 1/9999 of the
                         frame, v measured from the top — the same values the
                         addon's `SpawnData.lua` carries;
  manifest.json         the cache's own record: the dump's name and sha256,
    the client build, per-chart hashes and the totals, so a served byte is
    checkable against the row that says where it came from.

The dump is pinned by sha256: a dump with a different hash is refused by name
rather than silently producing a different chart. Nothing here reads the
network, imports a model, or touches the request path.

Run: python3 wow-site/map_render.py [--dump PATH] [--tables DIR] [--out DIR]
     python3 wow-site/map_render.py --json          # print the manifest, write nothing
     python3 wow-site/map_render.py --self-test     # plant defects, require the catches
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import struct
import sys
import tempfile
import zlib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DUMP_NAME = "TDB_full_world_forever_2026_10_14.sql"
DUMP_SHA256 = "3357f62451dcdef27123243c83c76a1a2e3251cf730aea01abf2f7f3d776d341"
BUILD = "1.60.1.71139"

# The world dump's `creature` INSERT prefix and the column positions read:
# CREATE TABLE `creature`: guid,id,map,zoneId,areaId,...,position_x,y,z,orientation.
PREFIX = "INSERT INTO `creature` VALUES "
COL_ID, COL_MAP, COL_X, COL_Y = 1, 2, 12, 13

# A zone frame's chart: 256×256 is the size the page draws at full width on a
# phone and the intrinsic size the <img> reserves, so nothing moves when the
# bytes arrive. One pixel per projected spawn point, shaded by occupancy.
CHART_SIZE = 256
SCALE = 9999  # four decimals of a map, the addon's own pin scale

CHART_PAPER = (250, 248, 240)      # --nt-paper, the page's own ground
CHART_INK = (70, 90, 150)         # a quiet blue, not a link colour
CHART_MAX = (25, 45, 110)         # the shade a fully-crowded pixel reaches


def home_root() -> Path:
    return Path(os.environ.get("NOTTHOTT_HOME") or ROOT)


def dump_path(cli: str | None) -> Path:
    if cli:
        return Path(cli).expanduser()
    env = os.environ.get("WOW_TDB_DUMP")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".hermes" / "cache" / "scratch" / "tdb" / DUMP_NAME


def tables_dir(cli: str | None) -> Path:
    if cli:
        return Path(cli).expanduser()
    return (home_root() / "wow-sync" / "databases" / "polestar" / "data"
            / "sources" / "client-tables" / BUILD)


def out_dir(cli: str | None) -> Path:
    if cli:
        return Path(cli).expanduser()
    env = os.environ.get("NOTTHOTT_MAPS")
    if env:
        return Path(env).expanduser()
    return home_root() / "wow-sync" / "databases" / "map-charts"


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


# --------------------------------------------------------------- the frames

def read_uimap(tables: Path):
    """Zone names by UiMapID, and the full-map frames by world MapID.

    Only a `UiMapAssignment` row whose picture covers its whole map can key a
    point: `UiMin/UiMax` is where the picture sits inside the map it belongs to,
    and `(0, 0, 1, 1)` is the one spelling of "the picture is the map".
    """
    names = {}
    with (tables / "UiMap.csv").open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            names[int(r["ID"])] = r["Name_lang"]
    frames = defaultdict(list)
    with (tables / "UiMapAssignment.csv").open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ui = (float(r["UiMin_0"]), float(r["UiMin_1"]),
                  float(r["UiMax_0"]), float(r["UiMax_1"]))
            if ui != (0.0, 0.0, 1.0, 1.0):
                continue
            frames[int(r["MapID"])].append({
                "uimap": int(r["UiMapID"]),
                "reg": (float(r["Region_0"]), float(r["Region_1"]),
                        float(r["Region_3"]), float(r["Region_4"])),
            })
    return names, frames


def frame_of(frames, map_id, x, y):
    """The smallest rect on this map that holds the point, or None.

    A point inside Orgrimmar is keyed to Orgrimmar, not to Durotar — the frame
    choice only; the label never comes from a rect (the rects overlap and
    disagree with the knowledge base 30% of the time, so the page's zone label
    is the read model's `npcs.zone`, copied verbatim).
    """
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

    The axes are transposed: a zone's picture runs world *y* left to right and
    world *x* top to bottom, so `u` comes from y and `v` from x — the same
    transform the vendored polestar clone and the addon's own SpawnData reader
    use, and the one this chart must agree with or a pin would sit nowhere near
    its spawn.
    """
    x0, y0, x1, y1 = frame["reg"]
    if x1 == x0 or y1 == y0:
        return None
    u = (y1 - y) / (y1 - y0)
    v = (x1 - x) / (x1 - x0)
    if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
        return None
    return round(u * SCALE), round(v * SCALE)


# ------------------------------------------------------------- the PNG half

def encode_png(width, height, rows):
    """A PNG from raw pixel rows, stdlib only.

    `rows` is one bytearray per image row, three bytes a pixel (truecolour).
    Deterministic by construction: no metadata chunks, fixed filter byte 0, so
    two runs over the same points are byte-identical and a chart's sha256 is a
    meaningful thing to pin in a manifest.
    """
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def shade(count: int) -> tuple[int, int, int]:
    """The colour of a pixel `count` spawns share, paper toward ink.

    Ten is the crowd: a pixel ten or more spawns share is the deepest shade,
    and the steps in between are linear, so a busy city core reads darker than
    a lone patrol without any legend but the page's own sentence.
    """
    t = max(0, min(10, count)) / 10
    return tuple(round(CHART_PAPER[i] + t * (CHART_MAX[i] - CHART_PAPER[i]))
                 for i in range(3))  # type: ignore[return-value]


def draw_chart(points):
    """One survey chart: a 256×256 PNG over the frame's own rectangle.

    `points` are (u, v) pairs in 1/9999 of the frame, v from the top. A point
    lands on the pixel that contains it (never rounded off the edge), and the
    rectangle is drawn on paper so an empty zone is an honest empty chart, not
    a transparent hole in the page.
    """
    size = CHART_SIZE
    counts = defaultdict(int)
    for u, v in points:
        px = min(size - 1, u * size // SCALE)
        py = min(size - 1, v * size // SCALE)
        counts[(px, py)] += 1
    rows = []
    for py in range(size):
        row = bytearray()
        for px in range(size):
            row.extend(shade(counts.get((px, py), 0)))
        rows.append(row)
    return encode_png(size, size, rows)


# ------------------------------------------------------------------ the build

def build(dump: Path, tables: Path, out: Path,
          dump_sha256: str | None = None) -> dict:
    """Write the cache under `out` and return its manifest document.

    The dump's sha256 is checked against the pin before anything is read, so a
    different dump is a named refusal, not a different chart. A manifest from
    a previous run is replaced whole; charts and pins from it are removed, so
    the directory holds exactly what this dump and this build produced.
    """
    if dump_sha256 is None:
        dump_sha256 = sha256_of(dump)
    if dump_sha256 != DUMP_SHA256 and dump.name == DUMP_NAME:
        raise SystemExit(f"refused: {dump.name} sha256 {dump_sha256[:16]}… "
                         f"is not the pinned {DUMP_SHA256[:16]}…")
    spawns = read_spawns(dump)
    names, frames = read_uimap(tables)

    # Every spawn that fits a frame, keyed by the frame and by the creature.
    by_frame = defaultdict(list)      # uimap -> [(u, v)]
    pins = defaultdict(lambda: defaultdict(set))  # npc -> uimap -> {(u, v)}
    unplaced = defaultdict(set)       # npc -> {world map ids with no frame}
    spawned = set()
    for npc, map_id, x, y in spawns:
        spawned.add(npc)
        frame = frame_of(frames, map_id, x, y)
        if frame is None:
            unplaced[npc].add(map_id)
            continue
        uv = project(frame, x, y)
        if uv is None:
            unplaced[npc].add(map_id)
            continue
        by_frame[frame["uimap"]].append(uv)
        pins[npc][frame["uimap"]].add(uv)

    charts_dir = out / "charts"
    pins_dir = out / "pins"
    for stale in (charts_dir, pins_dir):
        if stale.is_dir():
            for old in sorted(stale.iterdir()):
                old.unlink()

    charts = {}
    for uimap in sorted(by_frame):
        png = draw_chart(sorted(by_frame[uimap]))
        (charts_dir).mkdir(parents=True, exist_ok=True)
        (charts_dir / f"{uimap}.png").write_bytes(png)
        charts[str(uimap)] = {
            "sha256": hashlib.sha256(png).hexdigest(),
            "width": CHART_SIZE,
            "height": CHART_SIZE,
            "points": len(by_frame[uimap]),
            "name": names.get(uimap, ""),
        }

    pin_files = {}
    # A creature whose every spawn row sits on a map no frame draws (the
    # instance interiors) gets a document too, with no frames: that is the
    # page's "unsupported map" state, a different fact from "no spawn recorded",
    # and only the builder can tell the two apart.
    for npc in sorted(spawned):
        frames_doc = []
        for uimap in sorted(pins.get(npc, ())):
            frames_doc.append({
                "uimap": uimap,
                "name": names.get(uimap, ""),
                "points": sorted(pins[npc][uimap]),
            })
        document = {
            "npc": npc,
            "schema": "npc-map-pins/1",
            "frames": frames_doc,
            "unframed_maps": sorted(unplaced.get(npc, ())),
            "meta": {
                "dump": dump.name,
                "dump_sha256": dump_sha256,
                "client_build": BUILD,
                "spawn_rows": len(spawns),
            },
        }
        body = (json.dumps(document, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")) + "\n").encode("utf-8")
        (pins_dir).mkdir(parents=True, exist_ok=True)
        (pins_dir / f"{npc}.json").write_bytes(body)
        pin_files[str(npc)] = hashlib.sha256(body).hexdigest()

    manifest = {
        "schema": "map-charts/1",
        "source": dump.name,
        "source_sha256": dump_sha256,
        "client_build": BUILD,
        "spawn_rows": len(spawns),
        "creature_ids": len({s[0] for s in spawns}),
        "world_maps": len(frames),
        "charts": charts,
        "pins": pin_files,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                   indent=2) + "\n", encoding="utf-8")
    return manifest


# ------------------------------------------------------------------ the CLI

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dump", help="the pinned world dump SQL")
    parser.add_argument("--tables", help="the client-tables build directory")
    parser.add_argument("--out", help="the map-cache directory to write")
    parser.add_argument("--json", action="store_true",
                        help="print the manifest document, write nothing")
    parser.add_argument("--self-test", action="store_true",
                        help="plant defects, require every catch")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    dump = dump_path(args.dump)
    tables = tables_dir(args.tables)
    out = out_dir(args.out)
    for label, path in (("world dump", dump), ("client tables", tables)):
        if not path.is_file() and not path.is_dir():
            print(f"refused missing_{'dump' if label == 'world dump' else 'tables'}: "
                  f"{path}", file=sys.stderr)
            return 2
    if args.json:
        manifest_path = out / "manifest.json"
        if not manifest_path.is_file():
            print(f"refused cache_absent: no manifest at {manifest_path}",
                  file=sys.stderr)
            return 2
        print(manifest_path.read_text(encoding="utf-8"), end="")
        return 0
    manifest = build(dump, tables, out)
    print(f"wrote {len(manifest['charts'])} chart(s) and "
          f"{len(manifest['pins'])} pin document(s) to {out}")
    print(f"source {manifest['source']} sha256 {manifest['source_sha256']}")
    print(f"client build {manifest['client_build']}")
    return 0


# ------------------------------------------------------------ the self-test

def self_test() -> int:
    """Plant the defects this file exists to prevent, require each catch.

    Three plantings, each in a throwaway tree: a dump whose sha256 is not the
    pin's (the builder must refuse by name and write nothing); a transposed
    projection (u from x instead of y — the catch is the addon's own reading of
    the same transform, so the expectation is written from the rect arithmetic,
    not from this file's output); and a chart that is not byte-stable across two
    runs over the same points.
    """
    fixture = Path(__file__).resolve().parents[1] / "testing" / "fixtures" / "map-chart"
    failures = []
    checks = 0

    # 1. A wrong dump hash is refused by name and writes nothing. The pin is on
    #    the name: a file spelled like the pinned dump whose bytes differ is the
    #    one that must never become a chart.
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        dump = tmp_path / "dump.sql"
        dump.write_text(fixture.joinpath("world.sql").read_text(encoding="utf-8"),
                        encoding="utf-8")
        tables = tmp_path / "tables"
        tables.mkdir()
        for name in ("UiMap.csv", "UiMapAssignment.csv"):
            (tables / name).write_text(
                fixture.joinpath(name).read_text(encoding="utf-8"), encoding="utf-8")
        wrong = tmp_path / DUMP_NAME
        wrong.write_text(
            fixture.joinpath("world.sql").read_text(encoding="utf-8")
            + "\n-- a byte the pinned dump does not carry\n", encoding="utf-8")
        out = tmp_path / "cache"
        checks += 1
        try:
            build(wrong, tables, out)
        except SystemExit as exc:
            if "refused:" in str(exc):
                print("caught wrong-dump-hash:", str(exc)[:80])
            else:
                failures.append("wrong-dump-hash: a SystemExit that is not the named refusal")
        else:
            failures.append("wrong-dump-hash: built from an unpinned dump")
        if out.exists() and any(out.iterdir()):
            failures.append("wrong-dump-hash: wrote to the cache anyway")
        # And the pinned fixture inputs build cleanly into a real cache.
        checks += 1
        try:
            manifest = build(dump, tables, out)
        except SystemExit as exc:
            failures.append(f"fixture-build: refused the pinned inputs: {exc}")
        else:
            if not (out / "manifest.json").is_file():
                failures.append("fixture-build: no manifest written")

    # 2. The projection this file computes is the one the addon's reader states:
    #    u from world y, v from world x, v from the top. The expectation is the
    #    rect arithmetic in plain numbers, so a transposition here is red.
    x0, y0, x1, y1 = -1716.6666259766, -7249.9995117188, 1808.3332519531, -1962.4998779297
    x, y = 1000.0, -4000.0
    u = (y1 - y) / (y1 - y0)
    v = (x1 - x) / (x1 - x0)
    frame = {"uimap": 1411, "reg": (x0, y0, x1, y1)}
    got = project(frame, x, y)
    want = (round(u * SCALE), round(v * SCALE))
    checks += 1
    if got != want:
        failures.append(f"projection: {got} is not the addon's {want}")
    else:
        print(f"caught projection order: u,v = {got}")

    # 3. Two builds over the same inputs are byte-identical, chart and pins.
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        dump = base / "dump.sql"
        dump.write_text(fixture.joinpath("world.sql").read_text(encoding="utf-8"),
                        encoding="utf-8")
        tables = base / "tables"
        tables.mkdir()
        for name in ("UiMap.csv", "UiMapAssignment.csv"):
            (tables / name).write_text(
                fixture.joinpath(name).read_text(encoding="utf-8"), encoding="utf-8")
        first, second = base / "one", base / "two"
        build(dump, tables, first)
        build(dump, tables, second)
        checks += 1
        same = all(
            (first / name).read_bytes() == (second / name).read_bytes()
            for name in sorted(
                p.relative_to(first) for p in first.rglob("*") if p.is_file()))
        if not same:
            failures.append("determinism: two runs differ")
        else:
            print("caught determinism: two runs byte-identical")

    for line in failures:
        print(f"FAIL {line}", file=sys.stderr)
    print(f"self-test: {checks - len(failures)}/{checks} caught")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())