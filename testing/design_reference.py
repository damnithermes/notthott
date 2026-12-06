#!/usr/bin/env python3
"""design_reference.py — the archived Thottbot reference against our 2006 skin, in numbers.

Reads the captures under `lab/design/reference/captures/`, the probe sidecars
written when each page was rendered, `PROVENANCE.md`, this tree's tokens and the
type table in `docs/design-system.md` §3.1, and prints one delta per property:

  palette      the top colours by pixel count, each matched to the nearest
               `--nt-*` colour token, with the CIE76 colour distance
  type ramp    family, size and line box per text role, against §3.1
  density      row height, cell padding, cell border and head fill, against
               the dense table in `theme-2006.css`
  link/visited the reference's `a` colours, against `--nt-link` and
               `--nt-link-visited`

Why a probe sidecar and not the stylesheet: computed values are what the reader
saw. `captures/probes/<capture>.json` records them from the rendered page at
archive time (family, size, line box, padding, border, row heights, and the
colour a link computed to). The palette comes from the PNG itself, decoded
here — no Pillow, no ImageMagick, standard library only.

Provenance is enforced, not described: every capture must carry exactly one row
in `PROVENANCE.md` whose sha256 equals the file's, and a capture without a row
or with a wrong hash is refused by name. The same holds for the probe sidecars
that supply type, density and link colour — a probe with no row, or whose hash
disagrees with its row, is refused by name too, because a capture's hash covers
the pixels and not the numbers read out of them. `--self-test` plants each
defect in a temporary tree and requires each refusal.

    python3 testing/design_reference.py
    python3 testing/design_reference.py --json
    python3 testing/design_reference.py --self-test
    python3 testing/design_reference.py --replay lab/design/reference/expected.json
    python3 testing/design_reference.py --check-bindings
    python3 testing/design_reference.py --header

Exit 0 = a report (or a passing self-test); 1 = no captures; 2 = a refusal.

It lives under `testing/` and not beside the captures: `process_watchdog.py`
recognises capability scripts only at `testing/*.py` and
`wow-*/router/scripts/*.py`, so an instrument left in `lab/` would be invisible
to the proof gate and its proof could never be adjudicated.

Bindings: reads `captures/*.png` (source: varies false — the set on disk),
`captures/probes/*.json` (source: one per capture, varies false),
`captures/probes/*.css` (source: the archived stylesheet, varies false),
`PROVENANCE.md` (source: varies false), `wow-site/static/tokens.css` (source),
`wow-site/static/theme-2006.css` (source), `docs/design-system.md` (source).
Writes nothing. Every row carries `property`, `reference`, `ours`, `delta`,
`unit` — `check_rows()` fails a row that drops one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURE_DIR = "lab/design/reference/captures"
PROVENANCE = "lab/design/reference/PROVENANCE.md"
TOKENS = "wow-site/static/tokens.css"
THEME = "wow-site/static/theme-2006.css"
STYLE = "wow-site/static/style.css"
DOC = "docs/design-system.md"
EXPECTED = "lab/design/reference/expected.json"

ROW_FIELDS = ("property", "reference", "ours", "delta", "unit")
BINDINGS = {
    "reads": (
        {"path": CAPTURE_DIR + "/*.png", "kind": "source", "varies": False,
         "note": "the archived capture set itself"},
        {"path": CAPTURE_DIR + "/probes/*.json", "kind": "source", "varies": False,
         "note": "computed styles recorded when the page was rendered"},
        {"path": CAPTURE_DIR + "/probes/*.css", "kind": "source", "varies": False,
         "note": "the archived stylesheet the visited colour is read from"},
        {"path": PROVENANCE, "kind": "source", "varies": False,
         "note": "the six fields every capture must carry"},
        {"path": TOKENS, "kind": "source", "varies": True,
         "note": "--nt-* values reach the palette, density and link rows"},
        {"path": DOC, "kind": "source", "varies": True,
         "note": "§3.1's type table reaches the type rows"},
        {"path": THEME, "kind": "source", "varies": False,
         "note": "read for presence; the dense-table rules it names are the 'ours' side"},
        {"path": STYLE, "kind": "source", "varies": False},
    ),
    "writes": ROW_FIELDS,
}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$")
SNAPSHOT = re.compile(r"^(\d{14}|live, \d{4}-\d{2}-\d{2})$")
SHA = re.compile(r"^[0-9a-f]{64}$")
PROVENANCE_HEADER = (
    "| file | source URL | captured at (ISO) | wayback snapshot id | sha256 | archivist |",
    "|---|---|---|---|---|---|",
)
SIDECAR_HEADER = ("| file | sha256 | what it is |", "|---|---|---|")
TABLE_EDGE_PX = 2  # Thottbot's table.report paints a 2px two-tone bevel; ours paints none


class Refusal(Exception):
    """A named refusal: what is wrong, and which file it is wrong in."""


def read(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        raise Refusal(f"missing input: {rel} is not at {path}")
    return path.read_text(encoding="utf-8")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ----------------------------------------------------------------- provenance

def parse_provenance(text: str, *, prefix: str = "captures/",
                     suffix: str = ".png") -> list[dict]:
    """The rows of the six-column capture table, validated. Raises on a bad shape.

    The shape is the same everywhere the six fields are recorded, so the other
    reader of this table — `lab/voice/harvest.py`, whose captures are archived
    HTML rather than PNGs — passes its own prefix and suffix instead of holding
    a second copy of the validator. The defaults are this directory's captures.
    """
    lines = text.splitlines()
    try:
        start = lines.index(PROVENANCE_HEADER[0])
    except ValueError:
        raise Refusal("provenance-header: PROVENANCE.md has no six-column capture table") from None
    rows: list[dict] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            break
        if stripped == PROVENANCE_HEADER[1]:
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) != 6:
            raise Refusal(
                f"provenance-row: {stripped[:60]!r} has {len(cells)} cells, needs 6 "
                "(file, source URL, captured at, snapshot id, sha256, archivist)")
        file_, source, captured, snapshot, digest, archivist = cells
        file_ = file_.strip("`")
        if not file_.startswith(prefix) or not file_.endswith(suffix):
            raise Refusal(f"provenance-file: {file_!r} is not a {prefix}*{suffix} path")
        if not source.startswith("http"):
            raise Refusal(f"provenance-source: {file_} names no http(s) source URL")
        if not ISO.match(captured):
            raise Refusal(f"provenance-captured-at: {file_} says {captured!r}, not an ISO instant")
        if not SNAPSHOT.match(snapshot):
            raise Refusal(
                f"provenance-snapshot: {file_} says {snapshot!r}, not a 14-digit wayback "
                "timestamp or 'live, YYYY-MM-DD'")
        if not SHA.match(digest):
            raise Refusal(f"provenance-sha256: {file_} carries {digest!r}, not a sha256")
        if len(archivist) < 3:
            raise Refusal(f"provenance-archivist: {file_} names nobody")
        rows.append({"file": file_, "source": source, "captured_at": captured,
                     "snapshot": snapshot, "sha256": digest, "archivist": archivist.strip("`")})
    return rows


def capture_path(root: Path, name: str) -> Path:
    """`captures/x.png` (the provenance spelling) -> the file on disk."""
    return root / CAPTURE_DIR / Path(name).name


def check_provenance(root: Path, rows: list[dict], captures: list[Path],
                     *, capture_dir: str = CAPTURE_DIR,
                     prefix: str = "captures/") -> dict:
    """One row per capture, every hash matching, nothing extra."""
    by_file = {}
    for row in rows:
        if row["file"] in by_file:
            raise Refusal(f"provenance-duplicate: {row['file']} has two rows; one capture, one row")
        by_file[row["file"]] = row
    names = {prefix + p.name for p in captures}
    for name in sorted(names):
        if name not in by_file:
            raise Refusal(
                f"provenance-less reference: {name} is in {capture_dir}/ with no row in "
                "PROVENANCE.md — a capture nobody dated is an undated screenshot")
        actual = sha256_of(root / capture_dir / Path(name).name)
        if actual != by_file[name]["sha256"]:
            raise Refusal(
                f"sha256 mismatch: {name} hashes to {actual}, PROVENANCE.md records "
                f"{by_file[name]['sha256']} — the file changed after it was recorded")
    for name in sorted(set(by_file) - names):
        raise Refusal(f"provenance-stale: PROVENANCE.md names {name}, which is not in captures/")
    return {row["file"]: row for row in rows}


def probe_path(root: Path, capture: Path) -> Path:
    return root / CAPTURE_DIR / "probes" / (capture.stem + ".json")


def parse_sidecars(text: str) -> list[dict]:
    """The rows of the probe/sha256 table, validated. Raises on a bad shape."""
    lines = text.splitlines()
    try:
        start = lines.index(SIDECAR_HEADER[0])
    except ValueError:
        raise Refusal(
            "sidecar-header: PROVENANCE.md has no file/sha256 table for the "
            "probes — the numbers would travel with no hash at all") from None
    rows: list[dict] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            break
        if stripped == SIDECAR_HEADER[1]:
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) != 3:
            raise Refusal(
                f"sidecar-row: {stripped[:60]!r} has {len(cells)} cells, needs 3 "
                "(file, sha256, what it is)")
        name, digest = cells[0].strip("`"), cells[1]
        if not name.startswith("probes/") or "/" in name[len("probes/"):]:
            raise Refusal(f"sidecar-file: {name!r} is not a probes/<file> path")
        if not SHA.match(digest):
            raise Refusal(f"sidecar-sha256: {name} carries {digest!r}, not a sha256")
        rows.append({"file": name, "sha256": digest})
    return rows


def check_sidecars(root: Path, text: str) -> dict:
    """One row per probe, every hash matching, nothing extra.

    A capture's sha256 covers the pixels and nothing else. Type, density and link
    colour are read from the probe sidecars, so a probe with no enforced hash lets
    a forged number into the report while every capture still checks out. This is
    the check that closes that: the same table, enforced rather than described.
    """
    by_file = {}
    for row in parse_sidecars(text):
        if row["file"] in by_file:
            raise Refusal(f"sidecar-duplicate: {row['file']} has two rows; one probe, one row")
        by_file[row["file"]] = row
    directory = root / CAPTURE_DIR / "probes"
    present = {f"probes/{p.name}" for p in directory.iterdir() if p.is_file()}
    for name in sorted(present):
        if name not in by_file:
            raise Refusal(
                f"sidecar-less: {name} supplies numbers to the report and has no "
                "sha256 row in PROVENANCE.md — a measurement nobody dated")
        actual = sha256_of(directory / Path(name).name)
        if actual != by_file[name]["sha256"]:
            raise Refusal(
                f"sidecar sha256 mismatch: {name} hashes to {actual}, PROVENANCE.md "
                f"records {by_file[name]['sha256']} — the numbers changed after "
                "they were recorded")
    for name in sorted(set(by_file) - present):
        raise Refusal(
            f"sidecar-stale: PROVENANCE.md names {name}, which is not in captures/probes/")
    return by_file


def load_probe(root: Path, capture: Path) -> dict:
    path = probe_path(root, capture)
    if not path.is_file():
        raise Refusal(
            f"probe-missing: {capture.name} has no computed-style probe at "
            f"{path.relative_to(root).as_posix()} — the palette could still be read, "
            "but type, density and link colour could not")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refusal(f"probe-unreadable: {path.name} is not JSON ({exc})") from exc
    for key in ("replay_url", "viewport"):
        if key not in data:
            raise Refusal(f"probe-incomplete: {path.name} carries no {key!r}")
    return data


# ------------------------------------------------------------------------ png

def png_header(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:33]
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise Refusal(f"not-a-png: {path.name} has no PNG signature and IHDR")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def read_png(path: Path) -> tuple[int, int, bytes]:
    """Decode an 8-bit RGB/RGBA non-interlaced PNG to (w, h, rgb bytes)."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise Refusal(f"not-a-png: {path.name} has no PNG signature")
    pos, width, height = 8, 0, 0
    depth = colour_type = interlace = None
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
    if depth != 8 or colour_type not in (2, 6) or interlace != 0:
        raise Refusal(
            f"png-unsupported: {path.name} is depth {depth}, colour type {colour_type}, "
            f"interlace {interlace}; this reader takes 8-bit RGB or RGBA, non-interlaced")
    raw = zlib.decompress(bytes(idat))
    bpp = 3 if colour_type == 2 else 4
    stride = width * bpp
    if len(raw) != height * (stride + 1):
        raise Refusal(
            f"png-truncated: {path.name} carries {len(raw)} bytes, needs "
            f"{height * (stride + 1)}")
    out = bytearray(width * height * 3)
    prev = bytearray(stride)
    for y in range(height):
        base = y * (stride + 1)
        kind = raw[base]
        line = bytearray(raw[base + 1:base + 1 + stride])
        if kind == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif kind == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif kind == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif kind == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up = prev[i]
                upleft = prev[i - bpp] if i >= bpp else 0
                pa = abs(up - upleft)
                pb = abs(left - upleft)
                pc = abs(left + up - 2 * upleft)
                pred = left if (pa <= pb and pa <= pc) else (up if pb <= pc else upleft)
                line[i] = (line[i] + pred) & 0xFF
        elif kind != 0:
            raise Refusal(f"png-filter: {path.name} row {y} uses filter type {kind}")
        prev = line
        start = y * width * 3
        if bpp == 3:
            out[start:start + width * 3] = line
        else:
            out[start:start + width * 3] = bytes(
                line[i] for i in range(stride) if i % 4 != 3)
    return width, height, bytes(out)


def colour_counts(path: Path) -> Counter:
    width, height, rgb = read_png(path)
    counts: Counter = Counter()
    for y in range(height):
        row = rgb[y * width * 3:(y + 1) * width * 3]
        counts.update(zip(row[0::3], row[1::3], row[2::3]))
    return counts


# ---------------------------------------------------------------------- colour

def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def rgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    def f(c: float) -> float:
        return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92

    red, green, blue = (f(v / 255) for v in rgb)
    x = (red * 0.4124 + green * 0.3576 + blue * 0.1805) / 0.95047
    y = (red * 0.2126 + green * 0.7152 + blue * 0.0722) / 1.00000
    z = (red * 0.0193 + green * 0.1192 + blue * 0.9505) / 1.08883

    def curve(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = curve(x), curve(y), curve(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = rgb_to_lab(a), rgb_to_lab(b)
    return round(sum((x - y) ** 2 for x, y in zip(la, lb)) ** 0.5, 2)


# ---------------------------------------------------------------------- inputs

def parse_tokens(text: str) -> dict[str, str]:
    """The `:root` declarations. A later @media redeclaration must not win."""
    tokens = {}
    for match in re.finditer(r"(--nt-[a-z0-9-]+)\s*:\s*([^;]+);", text):
        tokens.setdefault(match.group(1), match.group(2).strip())
    if "--nt-cell-pad" not in tokens or "--nt-link-visited" not in tokens:
        raise Refusal("tokens-incomplete: tokens.css has no --nt-cell-pad or --nt-link-visited")
    return tokens


def colour_tokens(tokens: dict[str, str]) -> dict[str, tuple[int, int, int]]:
    return {name: hex_to_rgb(value) for name, value in tokens.items() if HEX.match(value)}


def parse_type_table(doc: str) -> dict[str, str]:
    """§3.1's token table: `--nt-x` | value | used for."""
    start = doc.find("### 3.1 Type")
    end = doc.find("### 3.2 Space")
    if start < 0 or end < 0:
        raise Refusal("doc-incomplete: docs/design-system.md has no §3.1 Type table")
    table = {}
    for line in doc[start:end].splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0].startswith("--nt-"):
            table[cells[0]] = cells[1]
    for name in ("--nt-font-sans", "--nt-type-base", "--nt-leading", "--nt-type-table"):
        if name not in table:
            raise Refusal(f"doc-incomplete: §3.1 names no {name}")
    return table


def parse_css_visited(text: str) -> dict[str, str]:
    """The unscoped `a:visited { color: … }` rule in an archived stylesheet."""
    found = {}
    for match in re.finditer(r"(?:^|})\s*([^{}]*\ba:visited\b[^{}]*)\{([^}]*)\}", text):
        selector, body = match.group(1).strip(), match.group(2)
        if selector != "a:visited":
            continue
        colour = re.search(r"color\s*:\s*(#[0-9a-fA-F]{6})", body)
        if colour:
            found["a:visited"] = colour.group(1).lower()
    return found


def archived_visited(root: Path) -> tuple[str, str]:
    """(colour, stylesheet name) from the archived CSS beside the probes."""
    directory = root / CAPTURE_DIR / "probes"
    sheets = sorted(directory.glob("*.css"))
    if not sheets:
        raise Refusal(f"archive-missing: no archived stylesheet under {directory.relative_to(root).as_posix()}")
    colours = {}
    for sheet in sheets:
        for _selector, colour in parse_css_visited(sheet.read_text(encoding="utf-8", errors="replace")).items():
            colours.setdefault(colour, []).append(sheet.name)
    if not colours:
        raise Refusal("archive-missing: no unscoped `a:visited` colour in the archived stylesheets")
    if len(colours) > 1:
        raise Refusal(f"archive-disagrees: the archived stylesheets give {sorted(colours)} visited colours")
    colour, names = next(iter(colours.items()))
    return colour, names[0]


def px(value: str) -> float:
    return float(re.sub(r"[^0-9.].*$", "", value.strip()))


def families(value: str) -> list[str]:
    return [f.strip().strip('"').strip("'").lower() for f in value.split(",") if f.strip()]


def css_rgb(value: str) -> tuple[int, int, int] | None:
    match = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", value or "")
    return tuple(int(x) for x in match.groups()) if match else None  # type: ignore[return-value]


# --------------------------------------------------------------------- measure

def median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def weighted_median(pairs: list[tuple[float, int]]) -> float | None:
    pairs = [(v, w) for v, w in pairs if w > 0]
    if not pairs:
        return None
    pairs.sort()
    total = sum(w for _, w in pairs)
    running = 0
    for value, weight in pairs:
        running += weight
        if running >= total / 2:
            return value
    return pairs[-1][0]


def measure(root: Path) -> dict:
    captures = sorted((root / CAPTURE_DIR).glob("*.png"))
    if not captures:
        raise Refusal(f"no captures: {CAPTURE_DIR} holds no .png — nothing to measure")
    provenance = read(root, PROVENANCE)
    rows = check_provenance(root, parse_provenance(provenance), captures)
    check_sidecars(root, provenance)
    probes = {capture.name: load_probe(root, capture) for capture in captures}
    tokens = parse_tokens(read(root, TOKENS))
    type_table = parse_type_table(read(root, DOC))
    theme = read(root, THEME)
    read(root, STYLE)

    # palette: pixel counts over every capture, matched to the nearest token
    counts: Counter = Counter()
    for capture in captures:
        counts.update(colour_counts(capture))
    pixels = sum(counts.values())
    palette_tokens = colour_tokens(tokens)
    top = []
    for rgb, count in counts.most_common(8):
        name, token_rgb = min(palette_tokens.items(), key=lambda item: delta_e(rgb, item[1]))
        top.append({"rgb": rgb, "hex": "#%02x%02x%02x" % rgb, "share": round(100 * count / pixels, 2),
                    "token": name, "token_hex": "#%02x%02x%02x" % token_rgb,
                    "delta_e": delta_e(rgb, token_rgb)})
    palette_delta = round(sum(row["delta_e"] for row in top) / len(top), 2)

    # type ramp: per role, the reference median against the token
    def ramp_value(role: str, field: str) -> list[float]:
        values = []
        for probe in probes.values():
            node = (probe.get("ramp") or {}).get(role)
            if node:
                values.append(float(node[field]))
        return values

    def density_value(field: str) -> list[float]:
        values = []
        for probe in probes.values():
            node = probe.get("density") or {}
            if not node:
                continue
            if field in ("td_padding", "td_border_width"):
                part = node["td"][field.split("_", 1)[1]]
                values.append(median([float(x) for x in part]) or 0.0)
            else:
                values.append(float(node[field]))
        return values

    body_size = median(ramp_value("body", "font_size"))
    cell_size = median(ramp_value("td", "font_size"))
    th_size = median(ramp_value("th", "font_size"))
    title_size = median(ramp_value("body", "font_size"))
    line_box = median([p["line_box"]["body"]["line_box_px"] for p in probes.values() if "line_box" in p])
    title_block = [{k: p.get("title_block", {}).get(k) for k in ("font_size", "color", "background_color")}
                   for p in probes.values() if p.get("title_block")]
    title_px = median([t["font_size"] for t in title_block if t.get("font_size")])
    families_ref = Counter()
    for probe in probes.values():
        node = (probe.get("ramp") or {}).get("body")
        if node:
            families_ref[tuple(families(node["font_family"]))] += 1
    ref_family = list(families_ref.most_common(1)[0][0]) if families_ref else []
    our_family = families(type_table["--nt-font-sans"])
    shared = len(set(ref_family) & set(our_family))
    base = px(type_table["--nt-type-base"])
    leading = float(type_table["--nt-leading"])
    our_line = round(base * leading, 2)

    type_rows = [
        {"property": "family", "reference": ", ".join(ref_family) or "unknown",
         "ours": type_table["--nt-font-sans"], "delta": float(shared), "unit": "shared families"},
        {"property": "body size", "reference": body_size, "ours": base,
         "delta": round(body_size - base, 2), "unit": "px"},
        {"property": "body line box", "reference": line_box, "ours": our_line,
         "delta": round(line_box - our_line, 2), "unit": "px"},
        {"property": "page title size", "reference": title_px,
         "ours": px(type_table["--nt-type-h1"]),
         "delta": round(title_px - px(type_table["--nt-type-h1"]), 2), "unit": "px"},
        {"property": "table cell size", "reference": cell_size,
         "ours": px(type_table["--nt-type-table"]),
         "delta": round(cell_size - px(type_table["--nt-type-table"]), 2), "unit": "px"},
        {"property": "table head size", "reference": th_size,
         "ours": px(type_table["--nt-type-th"]),
         "delta": round(th_size - px(type_table["--nt-type-th"]), 2), "unit": "px"},
    ]
    ramp_delta = round(max(abs(row["delta"]) for row in type_rows[1:]), 2)

    # density
    row_heights = []
    for probe in probes.values():
        node = probe.get("density") or {}
        for height in node.get("row_heights") or []:
            if float(height) > 0:  # a zero-height row is a spacer or hidden, not a data row
                row_heights.append((float(height), 1))
    ref_row = weighted_median(row_heights)
    our_row = round(px(type_table["--nt-type-table"]) * leading + 2 * 2 + 1, 2)
    pad_v = median(density_value("td_padding"))
    our_pad = tokens["--nt-cell-pad"].split()
    our_pad_v = px(our_pad[0])
    pad_h = median([float(median([float(x) for x in (p["density"] or {})["td"]["padding"]]))
                    for p in probes.values() if p.get("density")] or [0])
    our_pad_h = px(our_pad[1]) if len(our_pad) > 1 else px(our_pad[0])
    border_ref = median(density_value("td_border_width") or [0])
    cell_colour = css_rgb(([p["density"]["td"]["border_color"] for p in probes.values() if p.get("density")] or [None])[0])
    head_bg = css_rgb(([p["density"]["th"]["background_color"] for p in probes.values() if p.get("density")] or [None])[0])
    edges = [max((p.get("density") or {}).get("table_style", {}).get("border_width") or [0])
             for p in probes.values() if p.get("density")]
    ref_edge = max(edges) if edges else float(TABLE_EDGE_PX)
    density_rows = [
        {"property": "row height", "reference": ref_row, "ours": our_row,
         "delta": round(ref_row - our_row, 2), "unit": "px"},
        {"property": "cell padding, vertical", "reference": pad_v, "ours": our_pad_v,
         "delta": round(pad_v - our_pad_v, 2), "unit": "px"},
        {"property": "cell padding, horizontal", "reference": pad_h, "ours": our_pad_h,
         "delta": round(pad_h - our_pad_h, 2), "unit": "px"},
        {"property": "cell border width", "reference": border_ref, "ours": px(tokens["--nt-border"]),
         "delta": round(border_ref - px(tokens["--nt-border"]), 2), "unit": "px"},
        {"property": "cell border colour",
         "reference": "#%02x%02x%02x" % cell_colour if cell_colour else "unknown",
         "ours": tokens["--nt-cell"],
         "delta": delta_e(cell_colour, hex_to_rgb(tokens["--nt-cell"])) if cell_colour else None,
         "unit": "dE"},
        {"property": "head fill",
         "reference": "#%02x%02x%02x" % head_bg if head_bg else "unknown",
         "ours": tokens["--nt-band"],
         "delta": delta_e(head_bg, hex_to_rgb(tokens["--nt-band"])) if head_bg else None,
         "unit": "dE"},
        {"property": "table edge", "reference": float(ref_edge), "ours": 0.0,
         "delta": round(float(ref_edge), 2), "unit": "px"},
    ]
    density_delta = round(abs(density_rows[0]["delta"]), 2)

    # link and visited
    link_ref = None
    for probe in probes.values():
        colour = css_rgb(((probe.get("link") or {}).get("color") or ""))
        if colour:
            link_ref = colour
            break
    if link_ref is None:
        raise Refusal("probe-incomplete: no probe records a computed link colour")
    visited_hex, visited_sheet = archived_visited(root)
    link_rows = [
        {"property": "link colour", "reference": "#%02x%02x%02x" % link_ref,
         "ours": tokens["--nt-link"], "delta": delta_e(link_ref, hex_to_rgb(tokens["--nt-link"])),
         "unit": "dE"},
        {"property": "visited colour", "reference": visited_hex, "ours": tokens["--nt-link-visited"],
         "delta": delta_e(hex_to_rgb(visited_hex), hex_to_rgb(tokens["--nt-link-visited"])),
         "unit": "dE"},
    ]
    for block in (type_rows, density_rows, link_rows):
        check_rows(block)

    checked = max((capture_path(root, row["file"]).stat().st_mtime for row in rows.values()))
    return {
        "header": {
            "source": CAPTURE_DIR,
            "captures": len(captures),
            "pixels": pixels,
            "tokens": TOKENS,
            "type_doc": DOC + " §3.1",
            "visited_stylesheet": visited_sheet,
            "content_checked_at": iso_instant(checked),
            "provenance_rows": len(rows),
            "bindings": {read["path"]: read["varies"] for read in BINDINGS["reads"]},
            "writes": list(BINDINGS["writes"]),
        },
        "palette": {"rows": top, "mean_delta_e": palette_delta},
        "type": {"rows": type_rows, "max_abs_size_delta_px": ramp_delta},
        "density": {"rows": density_rows, "row_height_delta_px": density_delta},
        "link": {"rows": link_rows},
        "captures": [{"file": row["file"], "snapshot": row["snapshot"],
                      "captured_at": row["captured_at"], "source": row["source"]}
                     for row in rows.values()],
        "theme_read": bool(theme),
    }


def check_rows(rows: list[dict]) -> None:
    """Every row carries the five declared fields; a drifting row is refused."""
    for row in rows:
        missing = [field for field in ROW_FIELDS if field not in row]
        if missing:
            raise Refusal(f"bindings-drift: a row lost {', '.join(missing)}")
        if row["delta"] is None:
            raise Refusal(f"measurement-missing: {row['property']} has no delta")


# ---------------------------------------------------------------------- output

def render(report: dict) -> str:
    head = report["header"]
    out = []
    out.append("Thottbot reference vs this skin")
    out.append(f"  {head['captures']} captures, {head['pixels']:,} pixels, "
               f"{head['provenance_rows']} provenance rows, every sha256 matches")
    out.append(f"  source: {head['source']}   tokens: {head['tokens']}   type: {head['type_doc']}")
    out.append(f"  visited colour read from {head['visited_stylesheet']}")
    out.append("")
    out.append("PALETTE   top 8 colours by pixel count, nearest --nt-* token")
    out.append(f"  {'colour':<9}{'share':>7}  {'token':<22}{'token hex':<11}{'dE':>6}")
    for row in report["palette"]["rows"]:
        out.append(f"  {row['hex']:<9}{row['share']:>6.2f}%  {row['token']:<22}{row['token_hex']:<11}{row['delta_e']:>6.2f}")
    out.append(f"  mean dE of the top 8: {report['palette']['mean_delta_e']}")
    out.append("")
    out.append("TYPE RAMP   reference median vs docs/design-system.md §3.1")
    out.append(f"  {'role':<20}{'reference':<40}{'ours':<40}{'delta':>9}")
    for row in report["type"]["rows"]:
        ref = row["reference"] if isinstance(row["reference"], str) else f"{row['reference']:.2f}"
        ours = row["ours"] if isinstance(row["ours"], str) else f"{row['ours']:.2f}"
        out.append(f"  {row['property']:<20}{ref[:38]:<40}{ours[:38]:<40}{row['delta']:>+9.2f} {row['unit']}")
    out.append("")
    out.append("DENSITY   reference median vs the dense table in theme-2006.css")
    out.append(f"  {'property':<26}{'reference':<16}{'ours':<12}{'delta':>9}")
    for row in report["density"]["rows"]:
        ref = row["reference"] if isinstance(row["reference"], str) else f"{row['reference']:.2f}"
        ours = row["ours"] if isinstance(row["ours"], str) else f"{row['ours']:.2f}"
        out.append(f"  {row['property']:<26}{ref:<16}{ours:<12}{row['delta']:>+9.2f} {row['unit']}")
    out.append("")
    out.append("LINK / VISITED   reference CSS colour vs the link tokens")
    out.append(f"  {'property':<18}{'reference':<12}{'ours':<12}{'delta':>9}")
    for row in report["link"]["rows"]:
        out.append(f"  {row['property']:<18}{row['reference']:<12}{row['ours']:<12}{row['delta']:>+9.2f} dE")
    out.append("")
    out.append("SUMMARY   one number per property")
    out.append(f"  palette      mean dE of the top 8 colours: {report['palette']['mean_delta_e']}")
    out.append(f"  type ramp    largest size delta: {report['type']['max_abs_size_delta_px']} px")
    out.append(f"  density      row-height delta: {report['density']['row_height_delta_px']} px")
    out.append(f"  link         link {report['link']['rows'][0]['delta']} dE, "
               f"visited {report['link']['rows'][1]['delta']} dE")
    return "\n".join(out)


# --------------------------------------------------------------------- replay

def iso_instant(epoch: float) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def header_document(root: Path) -> dict:
    """The header alone: provenance verified, no pixel decoding."""
    captures = sorted((root / CAPTURE_DIR).glob("*.png"))
    if not captures:
        raise Refusal(f"no captures: {CAPTURE_DIR} holds no .png — nothing to measure")
    provenance = read(root, PROVENANCE)
    rows = check_provenance(root, parse_provenance(provenance), captures)
    sidecars = check_sidecars(root, provenance)
    checked = max(capture_path(root, row["file"]).stat().st_mtime for row in rows.values())
    return {"header": {
        "source": CAPTURE_DIR,
        "build": "testing/design_reference.py",
        "captures": len(captures),
        "generated_at": iso_instant(checked),
        "content_checked_at": iso_instant(checked),
        "provenance_rows": len(rows),
        "sidecar_rows": len(sidecars),
        "bindings": {read["path"]: read["varies"] for read in BINDINGS["reads"]},
        "writes": list(BINDINGS["writes"]),
    }}


def check_bindings(root: Path) -> int:
    """A varying read must move the answer: mutate it, and require the delta to move."""
    import shutil
    import tempfile

    first = measure(root)
    base = first["type"]["rows"][1]["delta"]
    pad_base = first["density"]["rows"][2]["delta"]
    problems = []
    tokens_text = read(root, TOKENS)
    doc_text = read(root, DOC)
    token_anchor = "--nt-cell-pad: 2px 6px;"
    doc_anchor = "| `--nt-type-base` | `13px` |"
    if token_anchor not in tokens_text or doc_anchor not in doc_text:
        raise Refusal("bindings-anchor: tokens.css or §3.1 no longer carries the 2px 6px / 13px anchors")
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp)
        for rel in (PROVENANCE, THEME, STYLE):
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (tree / rel).write_bytes((root / rel).read_bytes())
        (tree / CAPTURE_DIR / "probes").mkdir(parents=True)
        for capture in (root / CAPTURE_DIR).glob("*.png"):
            shutil.copyfile(capture, tree / CAPTURE_DIR / capture.name)
        for side in (root / CAPTURE_DIR / "probes").iterdir():
            if side.is_file():
                shutil.copyfile(side, tree / CAPTURE_DIR / "probes" / side.name)

        (tree / TOKENS).parent.mkdir(parents=True, exist_ok=True)
        (tree / TOKENS).write_text(tokens_text.replace(token_anchor, "--nt-cell-pad: 2px 2px;"), encoding="utf-8")
        (tree / DOC).parent.mkdir(parents=True, exist_ok=True)
        (tree / DOC).write_text(doc_text, encoding="utf-8")
        moved = measure(tree)["density"]["rows"][2]["delta"]
        if moved == pad_base:
            problems.append(f"tokens.css: --nt-cell-pad 2px 6px -> 2px 2px left the horizontal pad delta at {pad_base}")
        else:
            print(f"PASS - bindings: tokens.css --nt-cell-pad 2px 6px -> 2px 2px moves the horizontal pad delta {pad_base} -> {moved}")

        (tree / TOKENS).write_text(tokens_text, encoding="utf-8")
        (tree / DOC).write_text(doc_text.replace(doc_anchor, "| `--nt-type-base` | `16px` |"), encoding="utf-8")
        moved = measure(tree)["type"]["rows"][1]["delta"]
        if moved == base:
            problems.append(f"§3.1: --nt-type-base 13px -> 16px left the body-size delta at {base}")
        else:
            print(f"PASS - bindings: §3.1 --nt-type-base 13px -> 16px moves the body-size delta {base} -> {moved}")
    if problems:
        for problem in problems:
            print(f"FAIL - {problem}")
        return 2
    print("PASS - 2/2 declared varying reads proven to reach the answer")
    return 0


def replay(report: dict, expected_path: Path) -> None:
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    actual = {
        "palette": report["palette"]["mean_delta_e"],
        "type": report["type"]["max_abs_size_delta_px"],
        "density": report["density"]["row_height_delta_px"],
        "link": report["link"]["rows"][0]["delta"],
        "visited": report["link"]["rows"][1]["delta"],
        "captures": report["header"]["captures"],
    }
    problems = []
    for key, want in expected.items():
        if key == "source":  # provenance of the expectation, not a measured value
            continue
        got = actual.get(key)
        if isinstance(want, (int, float)) and isinstance(got, (int, float)):
            if abs(got - want) > 0.011:
                problems.append(f"{key}: expected {want}, measured {got}")
        elif got != want:
            problems.append(f"{key}: expected {want!r}, measured {got!r}")
    if problems:
        raise Refusal("replay-drift: " + "; ".join(problems))
    print(f"PASS - replay: {len(expected)} frozen values still hold")


# ------------------------------------------------------------------ self-test

def write_png(path: Path, rows: list[list[tuple[int, int, int]]]) -> None:
    width, height = len(rows[0]), len(rows)
    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in rows)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    path.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw))
                     + chunk(b"IEND", b""))


def self_test(root: Path) -> int:
    """Three planted defects, each refused by name, on a temporary tree."""
    import tempfile

    source_rows = parse_provenance(read(root, PROVENANCE))
    source_capture = root / source_rows[0]["file"]
    source_probe = probe_path(root, source_capture)
    base = ["000000", "000055", "ffdd00", "ffffff"]
    samples = [[hex_to_rgb("#" + base[i % 4]) for i in range(4)] for _ in range(4)]

    def build(tree: Path, *, fabricated: bool = False, tamper: bool = False,
              attack_probe: bool = False) -> Path:
        (tree / CAPTURE_DIR / "probes").mkdir(parents=True)
        for rel in (TOKENS, THEME, STYLE, DOC):
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (tree / rel).write_bytes((root / rel).read_bytes())
        write_png(tree / CAPTURE_DIR / "good.png", samples)
        (tree / CAPTURE_DIR / "probes" / "good.json").write_bytes(source_probe.read_bytes())
        if fabricated:
            write_png(tree / CAPTURE_DIR / "fabricated.png", samples[::-1])
            (tree / CAPTURE_DIR / "probes" / "fabricated.json").write_bytes(source_probe.read_bytes())
        if tamper:
            write_png(tree / CAPTURE_DIR / "tampered.png", samples)
            (tree / CAPTURE_DIR / "probes" / "tampered.json").write_bytes(source_probe.read_bytes())
        if attack_probe:
            write_png(tree / CAPTURE_DIR / "second.png", samples)
            (tree / CAPTURE_DIR / "probes" / "second.json").write_bytes(source_probe.read_bytes())
        for sheet in (root / CAPTURE_DIR / "probes").glob("*.css"):
            (tree / CAPTURE_DIR / "probes" / sheet.name).write_bytes(sheet.read_bytes())
        rows = []
        good_sha = sha256_of(tree / CAPTURE_DIR / "good.png")
        rows.append(f"| `captures/good.png` | https://example.invalid/good | 2026-12-05T20:00:00-05:00 | 20070615023130 | {good_sha} | self-test |")
        if tamper:
            rows.append(f"| `captures/tampered.png` | https://example.invalid/tampered | 2026-12-05T20:00:00-05:00 | 20070615023130 | {'0' * 64} | self-test |")
        if attack_probe:
            second_sha = sha256_of(tree / CAPTURE_DIR / "second.png")
            rows.append(f"| `captures/second.png` | https://example.invalid/second | 2026-12-05T20:00:00-05:00 | 20070615023130 | {second_sha} | self-test |")
        sidecars = [f"| `probes/{path.name}` | {sha256_of(path)} | self-test sidecar |"
                    for path in sorted((tree / CAPTURE_DIR / "probes").iterdir())]
        body = "".join((
            "# Provenance\n\n", PROVENANCE_HEADER[0], "\n", PROVENANCE_HEADER[1], "\n",
            "\n".join(rows), "\n\n## Probe sidecars\n\n", SIDECAR_HEADER[0], "\n",
            SIDECAR_HEADER[1], "\n", "\n".join(sidecars), "\n"))
        (tree / PROVENANCE).write_text(body, encoding="utf-8")
        if attack_probe:
            # After the table is written, move the number the report reads.
            attacked = tree / CAPTURE_DIR / "probes" / "second.json"
            data = json.loads(attacked.read_text(encoding="utf-8"))
            data["ramp"]["body"]["font_size"] = 22
            attacked.write_text(json.dumps(data), encoding="utf-8")
        return tree

    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        clean = build(tmpdir / "clean")
        try:
            report = measure(clean)
            for key in ("palette", "type", "density", "link"):
                if key not in report:
                    failures.append(f"clean tree produced no {key} section")
            if not report["palette"]["rows"]:
                failures.append("clean tree produced no palette rows")
        except Refusal as exc:
            failures.append(f"clean tree was refused: {exc}")

        bad_row = build(tmpdir / "no-row", fabricated=True)
        try:
            measure(bad_row)
            failures.append("a capture with no provenance row was accepted")
        except Refusal as exc:
            if "provenance-less reference" not in str(exc) or "fabricated.png" not in str(exc):
                failures.append(f"the provenance-less capture was refused, but not by name: {exc}")
            else:
                print("PASS - no provenance row: refused by name (fabricated.png)")

        bad_hash = build(tmpdir / "bad-hash", tamper=True)
        try:
            measure(bad_hash)
            failures.append("a capture whose sha256 disagrees with its row was accepted")
        except Refusal as exc:
            if "sha256 mismatch" not in str(exc) or "tampered.png" not in str(exc):
                failures.append(f"the sha256-mismatched capture was refused, but not by name: {exc}")
            else:
                print("PASS - sha256 mismatch: refused by name (tampered.png)")

        bad_probe = build(tmpdir / "probe-tamper", attack_probe=True)
        try:
            measure(bad_probe)
            failures.append("a probe whose sha256 disagrees with its row was accepted")
        except Refusal as exc:
            if "sidecar sha256 mismatch" not in str(exc) or "second.json" not in str(exc):
                failures.append(f"the tampered probe was refused, but not by name: {exc}")
            else:
                print("PASS - probe sha256 mismatch: refused by name (probes/second.json)")

    if failures:
        for failure in failures:
            print(f"FAIL - {failure}")
        return 2
    print("PASS - 4/4 self-test cases; 3 planted defects refused, each by name")
    return 0


# ------------------------------------------------------------------------ main

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=None, help="tree to measure (default: this checkout)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--replay", default=None, help="compare the summary against a frozen JSON file")
    parser.add_argument("--check-bindings", action="store_true", help="prove each varying read reaches the answer")
    parser.add_argument("--header", action="store_true", help="print the provenance header as JSON and stop")
    parser.add_argument("--self-test", action="store_true", help="plant the two bad inputs and require each refusal")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve() if args.root else ROOT
    try:
        if args.self_test:
            return self_test(root)
        if args.header:
            print(json.dumps(header_document(root), indent=2, sort_keys=True))
            return 0
        if args.check_bindings:
            return check_bindings(root)
        report = measure(root)
        if args.replay:
            replay(report, Path(args.replay).resolve())
        print(json.dumps(report, indent=2, sort_keys=True) if args.json else render(report))
        return 0
    except Refusal as exc:
        print(f"REFUSED - {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
