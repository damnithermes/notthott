#!/usr/bin/env python3
"""map_gate.py — the chart cache, its pins, and its three absence states.

`wow-site/map_render.py` draws the site's zone survey charts offline from the
pinned world dump and the pinned client tables; `wow-site/server.py` serves
them at `/npc/{id}/map`, `/map/{uiMapID}.png` and `/map/pins/{npcID}.json`.
This gate is why those claims stay true on a checkout that holds none of the
pinned inputs: everything runs against the committed fixture under
`testing/fixtures/map-chart/`, a miniature of the dump's own `creature` rows
inside the real Durotar rectangle of build 1.60.1.71139.

Cases:

  builder-replay   the cache the builder writes from the fixture is the one
                    `expected.json` pins — manifest names the dump's sha256 and
                    the client build, the chart decodes as a 256×256 truecolour
                    PNG whose only non-paper pixels are the two the fixture's
                    spawn rows project to, and the pin documents carry the same
                    points the addon's own transform states (u from world y,
                    v from world x, v from the top)
  determinism       two builds over the same inputs are byte-identical — a
                    chart whose sha256 the manifest records cannot move
  route-states      the page answers 200 with the chart and the pin overlay
                    for a framed NPC, the named instance-only state for a
                    spawn on maps no frame draws, the named no-spawn state for
                    a creature the dump never recorded, and the NPC 404 for an
                    id the read model does not name
  route-closed      every other shape under `/map/` is a 404 — no listing, no
                    path traversal, no id-shaped string that is not an id —
                    and the pin route serves the builder's own bytes
  cold-cache        a host with no cache still answers: the page names the
                    absent cache and the builder, and the image route serves
                    the placeholder that names its UiMapID, never a broken image
  tamper            a chart byte that does not match the manifest's hash is
                    refused, not served

`--self-test` plants three defects in a throwaway copy of the module — the
hash check deleted from the chart reader, the no-spawn sentence replaced with
an unregistered wording, and the placeholder's UiMapID label dropped — and
requires each to turn this gate red naming its case.

Exit 0 pass, 1 failure, 2 usage or a failed self-test.

Run: python3 testing/map_gate.py
     python3 testing/map_gate.py --self-test
     python3 testing/map_gate.py --json
     python3 testing/map_gate.py --replay            # against the fixture's expected.json
     python3 testing/map_gate.py --check-bindings    # a sentinel spawn must move the answer
     python3 testing/map_gate.py --header            # provenance, as JSON
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "testing" / "fixtures" / "map-chart"
READ_DB = ROOT / "testing" / "fixtures" / "chat-read-model" / "read.db"

# The read-model fixture's own NPC (Brontus) stands twice inside the Durotar
# rectangle; 2113 has one spawn on instance map 5; 3074 has no spawn row; 99999
# is no NPC at all.
FRAMED_NPC = 5827
INSTANCE_NPC = 2113
UNSPAWNED_NPC = 3074
ABSENT_NPC = 99999
UIMAP = 1411

# The determinism contract surface. `reads` names what the gate's answer is
# bound to; `--check-bindings` proves the varying ones actually reach it by
# moving one and requiring the answer to move with it.
BINDINGS = {
    "reads": {
        "source": ("the committed fixture under testing/fixtures/map-chart "
                   "(world.sql, UiMap.csv, UiMapAssignment.csv) — varies with "
                   "the fixture: the charts and pin documents are its rows"),
        "request": ("the expectation document given to --replay (default the "
                    "fixture's own expected.json) — varies with the document"),
    },
    "writes": ["case", "source_sha256", "client_build", "charts", "pins"],
}

# A sentinel spawn appended by --check-bindings: guid unused by the fixture,
# creature 5827 (so the pin document must gain a point), inside the Durotar
# rectangle between the fixture's own two spawns.
SENTINEL_ROW = (90004, 5827, 1, 0, 0, "''", 0, 0, 0, 0, 0, 0, 500, -3500, 10, 1, 0, 0, 0)

failures: list[str] = []


def _fail(case, expected, got):
    failures.append(f"{case}: expected {expected!r}, got {got!r}")


def _require(case, condition, expected, got):
    if not condition:
        _fail(case, expected, got)
    return bool(condition)


def build_cache(out: Path, module_dir: Path, fixture: Path = FIXTURE):
    """The builder over a fixture, pointed at `out`."""
    sys.path.insert(0, str(module_dir))
    import map_render  # noqa: E402  (the module dir is a runtime choice)
    return map_render.build(fixture / "world.sql", fixture, out,
                            dump_sha256=map_render.sha256_of(fixture / "world.sql"))


# ------------------------------------------------------------- the PNG half

def decode_png(data: bytes):
    """(width, height, rows) from a truecolour PNG, stdlib only.

    The builder's writer emits no metadata and filter byte 0 on every row; the
    decoder asserts both rather than tolerating them, so a chart that changes
    shape is a red gate, not a quieter picture.
    """
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG signature"
    pos, width, height, rows, idat = 8, 0, 0, [], b""
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if tag == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
            assert (depth, colour) == (8, 2), f"IHDR depth/colour {(depth, colour)}"
        elif tag == b"IDAT":
            idat += body
        elif tag != b"IEND":
            raise AssertionError(f"unexpected chunk {tag!r}")
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * 3 + 1
    for y in range(height):
        row = raw[y * stride:(y + 1) * stride]
        assert row[0] == 0, f"row {y} filter byte {row[0]}"
        rows.append(row[1:])
    return width, height, rows


def case_builder_replay(module_dir: Path, expected: dict):
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "cache"
        manifest = build_cache(cache, module_dir)
        _require("builder-replay", manifest["source_sha256"] == expected["source_sha256"],
                 "the fixture dump's sha256", manifest["source_sha256"])
        _require("builder-replay", manifest["client_build"] == expected["client_build"],
                 "the client build", manifest["client_build"])
        chart = expected["charts"][str(UIMAP)]
        _require("builder-replay",
                 manifest["charts"][str(UIMAP)]["sha256"] == chart["sha256"],
                 "the pinned chart sha256", manifest["charts"][str(UIMAP)]["sha256"])
        png = (cache / "charts" / f"{UIMAP}.png").read_bytes()
        _require("builder-replay",
                 hashlib.sha256(png).hexdigest() == chart["sha256"],
                 "the chart file's own hash", hashlib.sha256(png).hexdigest())
        width, height, rows = decode_png(png)
        _require("builder-replay", (width, height) == (chart["width"], chart["height"]),
                 "the chart's size", (width, height))
        # Every pixel the fixture's two spawn rows land on is the one-dot shade;
        # everything else is the paper the builder draws, so the chart is the
        # data and not a default texture.
        paper = (250, 248, 240)
        ink = tuple(round(paper[i] + 0.1 * ((25, 45, 110)[i] - paper[i]))
                    for i in range(3))
        lit, dark = 0, 0
        for (px, py) in chart["pixels"]:
            got = tuple(rows[py][px * 3:px * 3 + 3])
            _require("builder-replay", got == ink, f"pixel ({px}, {py}) shaded", got)
            lit += 1
        for y in range(height):
            for x in range(width):
                if (x, y) not in map(tuple, chart["pixels"]) and \
                        tuple(rows[y][x * 3:x * 3 + 3]) != paper:
                    dark += 1
        _require("builder-replay", dark == 0, "no pixel lit but the spawn points", dark)
        # The pin documents carry the points the rect arithmetic states.
        for npc, want in expected["pins"].items():
            document = json.loads((cache / "pins" / f"{npc}.json").read_text("utf-8"))
            frames = [{"uimap": f["uimap"], "name": f["name"],
                       "points": [list(p) for p in f["points"]]}
                      for f in want["frames"]]
            _require("builder-replay", document["frames"] == frames,
                     f"npc {npc} pins from the rect arithmetic", document["frames"])
            _require("builder-replay", document["unframed_maps"] == want["unframed_maps"],
                     f"npc {npc} unframed maps", document["unframed_maps"])
            _require("builder-replay",
                     document["meta"]["dump_sha256"] == expected["source_sha256"],
                     "the pin document names the dump sha256",
                     document["meta"].get("dump_sha256"))
            _require("builder-replay",
                     document["meta"]["client_build"] == expected["client_build"],
                     "the pin document names the client build",
                     document["meta"].get("client_build"))


def case_determinism(module_dir: Path):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        one, two = base / "one", base / "two"
        build_cache(one, module_dir)
        build_cache(two, module_dir)
        names_one = sorted(p.relative_to(one) for p in one.rglob("*") if p.is_file())
        names_two = sorted(p.relative_to(two) for p in two.rglob("*") if p.is_file())
        _require("determinism", names_one == names_two, "the same file set",
                 f"{len(names_one)} vs {len(names_two)}")
        for name in names_one:
            if (one / name).read_bytes() != (two / name).read_bytes():
                _fail("determinism", f"{name} byte-identical", "differs")


def _respond(module_dir: Path, path: str, cache: Path):
    os.environ["NOTTHOTT_MAPS"] = str(cache)
    sys.path.insert(0, str(module_dir))
    import server  # noqa: E402  (the module dir is a runtime choice)
    return server.respond(path, {}, READ_DB, READ_DB)


def case_route_states(module_dir: Path):
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "cache"
        build_cache(cache, module_dir)
        status, ctype, body, headers = _respond(module_dir, f"/npc/{FRAMED_NPC}/map", cache)
        text = body.decode("utf-8")
        _require("route-states", status == 200, "200 for a framed NPC", status)
        _require("route-states", f"/map/{UIMAP}.png" in text,
                 "the chart route in the page", "absent")
        _require("route-states", "map-frame__pin" in text, "the pin overlay", "absent")
        _require("route-states", "left:385.3%;top:229.3%" in text,
                 "the pin at the projected point (3853, 2293) of 9999",
                 "not on the page")
        _require("route-states", "Not a reproduction of the in-game map" in text,
                 "the survey-chart attribution", "absent")
        status, _, body, _ = _respond(module_dir, f"/npc/{INSTANCE_NPC}/map", cache)
        _require("route-states", status == 200, "200 for an instance-only NPC", status)
        _require("route-states", b"no rectangle for (5)" in body,
                 "the instance-only state naming its map", body[:0])
        status, _, body, _ = _respond(module_dir, f"/npc/{UNSPAWNED_NPC}/map", cache)
        _require("route-states", status == 200, "200 for an unspawned NPC", status)
        _require("route-states", b"records no spawn for this creature" in body,
                 "the no-spawn state", body[:0])
        status, _, _, _ = _respond(module_dir, f"/npc/{ABSENT_NPC}/map", cache)
        _require("route-states", status == 404, "404 for an id that is no NPC", status)


def case_route_closed(module_dir: Path):
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "cache"
        build_cache(cache, module_dir)
        for path in ("/map", "/map/", "/map/0.png", "/map/-1.png",
                      "/map/1411.webp", "/map/../server.py",
                      "/map/pins/abc.json", "/map/pins/5827.jsonx",
                      "/map/pins/"):
            status, _, _, _ = _respond(module_dir, path, cache)
            _require("route-closed", status == 404, f"404 for {path}", status)
        status, ctype, body, headers = _respond(module_dir,
                                                "/map/pins/%d.json" % FRAMED_NPC, cache)
        _require("route-closed", status == 200, "200 for the pin document", status)
        _require("route-closed", "application/json" in ctype,
                 "the pin document's content type", ctype)
        _require("route-closed",
                 body == (cache / "pins" / f"{FRAMED_NPC}.json").read_bytes(),
                 "the builder's own bytes", "re-encoded")
        _require("route-closed", headers.get("X-Map-Status") == "served",
                 "X-Map-Status served", headers.get("X-Map-Status"))


def case_cold_cache(module_dir: Path):
    with tempfile.TemporaryDirectory() as tmp:
        cold = Path(tmp) / "nothing"  # deliberately never built
        status, _, body, _ = _respond(module_dir, f"/npc/{FRAMED_NPC}/map", cold)
        _require("cold-cache", status == 200, "200 on a cold host", status)
        _require("cold-cache", b"has not built the map-chart cache" in body,
                 "the page naming the absent cache", body[:0])
        _require("cold-cache", b"map_render.py" in body, "the builder named", body[:0])
        status, ctype, body, headers = _respond(module_dir, f"/map/{UIMAP}.png", cold)
        _require("cold-cache", status == 200, "the placeholder answers 200", status)
        _require("cold-cache", "image/svg+xml" in ctype, "an SVG placeholder", ctype)
        _require("cold-cache", b"UiMap 1411" in body,
                 "the placeholder names its UiMapID", body[:0])
        _require("cold-cache",
                 b'aria-label="chart not built: UiMap 1411"' in body,
                 "the placeholder's aria-label names the missing chart",
                 "the aria-label lost its label")
        _require("cold-cache", headers.get("X-Map-Status") == "missing",
                 "X-Map-Status missing", headers.get("X-Map-Status"))


def case_tamper(module_dir: Path):
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "cache"
        build_cache(cache, module_dir)
        chart = cache / "charts" / f"{UIMAP}.png"
        data = bytearray(chart.read_bytes())
        data[-20] ^= 0xFF
        chart.write_bytes(bytes(data))
        status, ctype, body, headers = _respond(module_dir, f"/map/{UIMAP}.png", cache)
        _require("tamper", status == 200, "the tampered chart refused, not 500", status)
        _require("tamper", "image/svg+xml" in ctype,
                 "the placeholder, not the tampered bytes", ctype)
        _require("tamper", headers.get("X-Map-Status") == "missing",
                 "X-Map-Status missing", headers.get("X-Map-Status"))


CASES = (("builder-replay", case_builder_replay),
         ("determinism", case_determinism),
         ("route-states", case_route_states),
         ("route-closed", case_route_closed),
         ("cold-cache", case_cold_cache),
         ("tamper", case_tamper))


def run_cases(module_dir: Path, only: str | None = None) -> int:
    expected = json.loads((FIXTURE / "expected.json").read_text("utf-8"))
    for name, case in CASES:
        if only and name != only:
            continue
        case(module_dir, expected) if name == "builder-replay" else case(module_dir)
    for line in failures:
        print(f"FAIL {line}", file=sys.stderr)
    total = len([n for n, _ in CASES if not only or n == only])
    caught = total - len([f for f in failures if f.startswith(tuple(
        n for n, _ in CASES if not only or n == only) + ("",)) if True]) if False else None
    if failures:
        print(f"map_gate: {len(failures)} failure(s)", file=sys.stderr)
        return 1
    print(f"map_gate: PASS — {total} case(s) green")
    return 0


# -------------------------------------------------- replay, bindings, header


def replay(expectation: Path, module_dir: Path) -> int:
    """The builder's cache against a hand-written expectation, field by field.

    The expectation is the fixture's own derivation (the arithmetic is in its
    `//` note, never dumped from the builder's output), so this is the replay
    the determinism contract holds: rows a human checked, compared exactly.
    """
    failures.clear()
    expected = json.loads(expectation.read_text(encoding="utf-8"))
    case_builder_replay(module_dir, expected)
    if failures:
        for line in failures:
            print(f"FAIL replay: {line}", file=sys.stderr)
        print(f"replay: {len(failures)} mismatched row(s) against {expectation}",
              file=sys.stderr)
        return 1
    print(f"replay: PASS — every row matches {expectation}")
    return 0


def check_bindings(module_dir: Path) -> int:
    """A varying read must reach the answer: a sentinel spawn appended to a
    throwaway copy of the fixture must move the chart's sha256 and add a point
    to the pin document. A read whose movement changes nothing is decorative,
    and a binding declaration that names it is worse than none."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "fixture"
        shutil.copytree(FIXTURE, copy)
        expected = json.loads((FIXTURE / "expected.json").read_text(encoding="utf-8"))
        baseline = build_cache(Path(tmp) / "baseline", module_dir, fixture=copy)
        pinned = expected["charts"][str(UIMAP)]["sha256"]
        if baseline["charts"][str(UIMAP)]["sha256"] != pinned:
            print("FAIL check-bindings: the pristine copy must reproduce the "
                  "pinned chart first", file=sys.stderr)
            return 1
        sql = (copy / "world.sql").read_text(encoding="utf-8").rstrip()
        if not sql.endswith(");"):
            print("FAIL check-bindings: unexpected world.sql tail", file=sys.stderr)
            return 1
        (copy / "world.sql").write_text(
            sql[:-1] + ",(" + ",".join(str(v) for v in SENTINEL_ROW) + ");\n",
            encoding="utf-8")
        moved = build_cache(Path(tmp) / "moved", module_dir, fixture=copy)
        chart_moved = moved["charts"][str(UIMAP)]["sha256"] != pinned
        pins = json.loads((Path(tmp) / "moved" / "pins" /
                          f"{FRAMED_NPC}.json").read_text(encoding="utf-8"))
        points = pins["frames"][0]["points"]
        sentinel = [p for p in points
                    if p not in expected["pins"][str(FRAMED_NPC)]["frames"][0]["points"]]
        if not chart_moved or not sentinel:
            print(f"FAIL check-bindings: the fixture read is decorative "
                  f"(chart moved: {chart_moved}, sentinel point: {sentinel})",
                  file=sys.stderr)
            return 1
        print("check-bindings: PASS — the sentinel spawn moved the chart "
              f"sha256 and added pin point {sentinel[0]}")
        return 0


def header() -> int:
    """The provenance of this gate's answer, as a JSON document."""
    git = subprocess.run(
        ["git", "log", "-1", "--format=%cI", "--",
         "testing/fixtures/map-chart/expected.json"],
        capture_output=True, text=True, cwd=ROOT)
    checked = git.stdout.strip() or "unrecorded"
    expected = json.loads((FIXTURE / "expected.json").read_text(encoding="utf-8"))
    print(json.dumps({
        "source": ("testing/fixtures/map-chart: world.sql (a miniature of the "
                   "pinned world dump), UiMap.csv, UiMapAssignment.csv, and "
                   "expected.json (hand-derived, never dumped from the builder)"),
        "build": expected["client_build"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "content_checked_at": checked,
    }, indent=2))
    return 0


# ------------------------------------------------------------- the self-test

# (mutation name, file, anchor, replacement) — each planted defect must turn
# the gate red naming the case that catches it.
PLANTS = (
    ("hash-check-deleted", "map_cache.py",
     'if hashlib.sha256(data).hexdigest() != entry.get("sha256"):',
     "if False:"),
    ("no-spawn-wording-dropped", "view.py",
     "The pinned world dump records no spawn for this creature, so ",
     "Nothing to show. "),
    ("placeholder-loses-uimap", "server.py",
     'aria-label="chart not built: {label}"',
     'aria-label="chart not built"'),
)
PLANT_CASE = {"hash-check-deleted": "tamper",
              "no-spawn-wording-dropped": "route-states",
              "placeholder-loses-uimap": "cold-cache"}


def self_test() -> int:
    """Plant each defect in a throwaway copy, require the gate to go red."""
    module_dir = Path(os.environ.get("MAP_GATE_MODULE", ROOT / "wow-site")).resolve()
    module_dir = Path(__file__).resolve().parents[1] / "wow-site"
    caught = 0
    for name, filename, anchor, replacement in PLANTS:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "wow-site"
            shutil.copytree(module_dir, copy,
                            ignore=shutil.ignore_patterns("__pycache__"))
            target = copy / filename
            text = target.read_text(encoding="utf-8")
            if anchor not in text:
                print(f"FAIL self-test: cannot plant {name}: {filename} changed",
                      file=sys.stderr)
                return 1
            target.write_text(text.replace(anchor, replacement, 1), encoding="utf-8")
            env = dict(os.environ, MAP_GATE_MODULE=str(copy),
                       PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()),
                 "--module-dir", str(copy),
                 "--only", PLANT_CASE[name]],
                capture_output=True, text=True, timeout=300, env=env)
            red = done.returncode != 0
            named = PLANT_CASE[name] in (done.stdout + done.stderr)
            if red and named:
                caught += 1
                print(f"caught {name}: the {PLANT_CASE[name]} case went red")
            else:
                print(f"FAIL self-test: {name} rc={done.returncode} "
                      f"names-case={named}", file=sys.stderr)
                print((done.stdout + done.stderr).strip()[:400], file=sys.stderr)
    print(f"self-test: {caught}/{len(PLANTS)} planted defects caught")
    return 0 if caught == len(PLANTS) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--module-dir", default=None,
                        help="the wow-site copy to gate (self-test plants here)")
    parser.add_argument("--only", default=None,
                        help="run one case by name")
    parser.add_argument("--json", action="store_true",
                        help="print the case list as a JSON document")
    parser.add_argument("--replay", nargs="?", metavar="EXPECTATION",
                        const=str(FIXTURE / "expected.json"), default=None,
                        help="the builder's cache against a hand-written "
                             "expectation (default: the fixture's expected.json)")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove the fixture read reaches the answer "
                             "(a sentinel spawn must move it)")
    parser.add_argument("--header", action="store_true",
                        help="print this gate's provenance as JSON")
    parser.add_argument("--self-test", action="store_true",
                        help="plant defects, require every catch")
    args = parser.parse_args(argv)
    module_dir = Path(args.module_dir).resolve() if args.module_dir \
        else ROOT / "wow-site"
    if args.self_test:
        return self_test()
    if args.header:
        return header()
    if args.check_bindings:
        return check_bindings(module_dir)
    if args.replay:
        return replay(Path(args.replay).resolve(), module_dir)
    if args.json:
        print(json.dumps({"cases": [n for n, _ in CASES]}, indent=2))
        return 0
    return run_cases(module_dir, args.only)


if __name__ == "__main__":
    sys.exit(main())