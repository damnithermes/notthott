#!/usr/bin/env python3
"""Extract the game client's item icons and decode them to PNG.

`Item.csv` names an icon for 18,448 of the 19,377 items `ItemSparse` can name
(95.2%), across 3,401 distinct icon file data ids. The bytes live in the game
client; `forge gamedata file --fdid <n>` writes one of them out exactly as
stored (BLP2, 64x64, DXT1 or DXT5), and `decode_blp.js` re-encodes the pixels as
PNG. That is the whole pipeline:

    forge gamedata file --fdid <n> --out <n>.blp     one process per icon
    node decode_blp.js --manifest <batch>.json       one process per batch

The cache is the client-derived root that already holds the tables, keyed by
build:

    wow-sync/databases/polestar/data/sources/client-tables/<build>/icons/<fdid>.png
    wow-sync/databases/polestar/data/sources/client-tables/<build>/icons/source.json

It is gitignored and never committed: Blizzard art is display-only (see
`wow-sync/router/recipes/client-icons.md`). `testing/vendor_gate.py` fails the
build if a `.blp` or an icon pack ever enters version control.

CLI:

    client_icons.py --stats                       what the tables and cache hold
    client_icons.py --export                      extract every missing icon
    client_icons.py --export --jobs 8 --limit 50  a first run, or a smoke test
    client_icons.py --export --fdid 135349        one icon, by hand
    client_icons.py --check                       exit 1 when icons are missing

`--export` is resumable: an fdid whose PNG exists is skipped, so an interrupted
run costs only the icons it had not reached. It prints one JSON object:

    {"ok": true, "build": "1.60.1.71139",
     "items_resolved": 18448, "items_unresolved": 929,
     "distinct_icons": 3401, "attempted": 3398, "extracted": 3374,
     "skipped_existing": 3, "encrypted": [{"fdid": 7929458, ...}],
     "failed": [], "pngs_on_disk": 3377, "seconds": 254.2}

The counts are the same shape `client_items.py --stats` prints: every named item
is resolved (the client gives it an icon) or unresolved (it does not). An fdid
whose chunk is TACT-encrypted is neither extracted nor failed: the client holds
the art, this install has no key, and the run records it under `encrypted` so
`--check` does not report a permanent miss.

Exit codes: 0 the run finished with every readable icon on disk, 1 some fdid
failed to extract or decode (listed by id), 2 the tables cannot be read, 3 a
tool is missing (forge, node, the decoder's node_modules).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import client_items

ROOT = client_items.ROOT
CLIENT = client_items.CLIENT
TABLES_ROOT = client_items.TABLES_ROOT
DECODER_DIR = Path(__file__).resolve().parent / "icons"
DECODER = DECODER_DIR / "decode_blp.js"
DECODER_MODULE = DECODER_DIR / "node_modules" / "@wowserhq" / "format"
DECODER_VERSION = "@wowserhq/format 0.28.0"

# forge writes BLP2 at 0.36 s a call on the reference host, mostly opening the
# client; eight at a time is what the disk tolerates without thrashing.
DEFAULT_JOBS = 8
MAX_JOBS = 32
# One node process per batch, not per icon: startup is the cost, not decoding.
DECODE_BATCH = 400


class IconError(RuntimeError):
    """The pipeline cannot run. The message names which tool is missing."""


class ToolMissing(IconError):
    """A tool the pipeline needs is not installed on this host (exit 3)."""


def _png_path(icons_dir: Path, fdid: int) -> Path:
    return Path(icons_dir) / f"{fdid}.png"


def _fdid_of(blp) -> int | None:
    """The fdid a staged `.blp` file is named for, when it is named for one."""
    try:
        return int(Path(str(blp)).stem)
    except (TypeError, ValueError):
        return None


def _read_icons(item_csv: Path) -> dict:
    """id -> icon file data id for every `Item.csv` row that names one.

    A zero or empty column is the client saying "no icon", so those ids are not
    in the map; they are not filled in from anywhere else.
    """
    icons = {}
    with Path(item_csv).open(encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        for needed in ("ID", "IconFileDataID"):
            if needed not in header:
                raise client_items.ItemTableError(
                    f"{Path(item_csv).name} lacks column {needed}; header is "
                    f"{header[:8]}...")
        for row in reader:
            try:
                item_id = int((row.get("ID") or "").strip())
                fdid = int((row.get("IconFileDataID") or "").strip())
            except (TypeError, ValueError):
                continue
            if item_id > 0 and fdid > 0:
                icons[item_id] = fdid
    return icons


def _resolve(build=None, tables_root=TABLES_ROOT):
    """(resolver, icons_dir, id -> fdid) for one build."""
    build_dir = client_items.find_build_dir(build, Path(tables_root))
    item_csv = build_dir / "Item.csv"
    if not item_csv.is_file():
        raise client_items.ItemTableError(
            f"no Item.csv in {build_dir}: run "
            f"`client_items.py --export --build {build_dir.name}` first")
    resolver = client_items.ItemResolver.load(build=build_dir.name,
                                              tables_root=Path(tables_root))
    return resolver, build_dir / "icons", _read_icons(item_csv)


def _read_source(icons_dir: Path) -> dict:
    path = Path(icons_dir) / "source.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _summary(resolver, icons_dir: Path, icons: dict, encrypted=None) -> dict:
    """The counts both `--stats` and `--export` print.

    An fdid the client serves from a TACT-encrypted chunk can never have a PNG
    on this host, so it is counted as encrypted rather than missing: the export
    run that met it records it in `source.json`, and every later read trusts
    that record instead of reporting 24 permanent misses.
    """
    named = resolver.ids()
    resolved = sum(1 for item_id in named if item_id in icons)
    distinct = sorted(set(icons.values()))
    known_encrypted = {int(f) for f in (encrypted if encrypted is not None
                                        else _read_source(icons_dir).get("encrypted") or [])
                       if str(f).isdigit()}
    on_disk = sum(1 for fdid in distinct if _png_path(icons_dir, fdid).is_file())
    blocked = sum(1 for fdid in distinct if fdid in known_encrypted)
    return {
        "build": resolver.build,
        "icons_dir": str(icons_dir),
        "items_named": len(named),
        "items_resolved": resolved,
        "items_unresolved": len(named) - resolved,
        "coverage": round(resolved / len(named), 4) if named else 0.0,
        "item_rows": resolver.item_stats.get("item_rows", 0),
        "distinct_icons": len(distinct),
        "pngs_on_disk": on_disk,
        "pngs_encrypted": blocked,
        "pngs_missing": len(distinct) - on_disk - blocked,
    }


def _forge_call(binary, defs, fdid: int, blp: Path) -> tuple:
    """One `forge gamedata file`. Returns `(error, encrypted, detail)`.

    `encrypted` is not an error: the tool says the chunk needs a TACT key it
    does not have, so the client holds the art and this install cannot read it.
    The BLP it wrote is zeros, not an icon, and is never decoded.
    """
    argv = [binary, "gamedata", "file", "--wow", str(CLIENT),
            "--fdid", str(fdid), "--out", str(blp)]
    if defs:
        argv += ["--defs", str(defs)]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "forge ran longer than 120s", False, ""
    output = "\n".join(part for part in (done.stdout, done.stderr) if part).strip()
    detail = " ".join(output.splitlines()[-2:])[:300]
    if "left as zeros" in output or "encrypted" in output.lower():
        return "", True, detail
    if done.returncode != 0:
        return f"forge exit {done.returncode}: {detail}", False, detail
    if not blp.is_file() or blp.stat().st_size < 16:
        return "forge wrote no file", False, detail
    return "", False, detail


def _decode(entries: list, node: str) -> list:
    """Decode (blp, png) pairs in batches; return [(blp, error)] failures."""
    failures = []
    for start in range(0, len(entries), DECODE_BATCH):
        batch = entries[start:start + DECODE_BATCH]
        handle, name = tempfile.mkstemp(prefix="icons-", suffix=".json")
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump([{"blp": str(blp), "png": str(png)} for blp, png in batch], fh)
        try:
            done = subprocess.run([node, str(DECODER), "--manifest", name],
                                  capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            failures.append((batch[0][0], "decoder ran longer than 600s"))
            continue
        finally:
            os.unlink(name)
        try:
            report = json.loads(done.stdout or "{}")
        except ValueError:
            report = {"failed": [{"blp": "batch",
                                  "error": (done.stderr or "")[:300]}]}
        for failure in report.get("failed") or []:
            failures.append((failure.get("blp"), str(failure.get("error"))[:200]))
        if done.returncode not in (0, 1):
            failures.append((batch[0][0],
                             f"decoder exit {done.returncode}: {(done.stderr or '')[:200]}"))
    return failures


def export_icons(resolver, icons_dir: Path, icons: dict, jobs: int = DEFAULT_JOBS,
                 forge=None, defs=None, fdids=None, limit=None) -> dict:
    """Extract and decode every missing icon; resumable, parallel, atomic."""
    binary = client_items.forge_binary(forge)
    node = shutil.which("node")
    if not node:
        raise ToolMissing("node not found: the BLP decoder needs it on PATH")
    if not DECODER.is_file():
        raise ToolMissing(f"no decoder at {DECODER}")
    if not DECODER_MODULE.is_dir():
        raise ToolMissing(
            f"decoder dependency missing: run `npm install --omit=dev` in "
            f"{DECODER_DIR} ({DECODER_VERSION})")
    defs = defs or os.environ.get("WOWDBDEFS")
    if not defs:
        raise ToolMissing(
            "forge needs a WoWDBDefs checkout: pass --defs DIR or set WOWDBDEFS "
            "(the vendored polestar checkout keeps one under its "
            "data/sources/wowdbdefs directory)")

    icons_dir = Path(icons_dir)
    icons_dir.mkdir(parents=True, exist_ok=True)
    if fdids:
        wanted = sorted({int(f) for f in fdids if int(f) > 0})
    else:
        wanted = sorted(set(icons.values()))
    missing = [f for f in wanted if not _png_path(icons_dir, f).is_file()]
    skipped = len(wanted) - len(missing)
    if limit is not None:
        missing = missing[:max(0, int(limit))]
    started = time.monotonic()

    failures = []
    encrypted = []
    extracted = 0
    # Phase 1: forge writes the BLP bytes, `jobs` at a time, into a staging
    # directory this run deletes. The client's art never sits in the cache.
    # Batches are decoded as they fill, so a killed run keeps the icons it had
    # already turned into PNG instead of losing one long extraction phase.
    with tempfile.TemporaryDirectory(prefix="blp-", dir=icons_dir) as staging:
        staging = Path(staging)

        def one(fdid):
            blp = staging / f"{fdid}.blp"
            return fdid, blp, _forge_call(binary, defs, fdid, blp)

        def flush(pairs):
            nonlocal extracted
            for blp, error in _decode(pairs, node):
                failures.append({"fdid": _fdid_of(blp), "error": error})
            extracted += sum(1 for _, png in pairs if png.is_file())
            pairs.clear()

        pending = []
        with ThreadPoolExecutor(max_workers=max(1, min(int(jobs), MAX_JOBS))) as pool:
            futures = [pool.submit(one, fdid) for fdid in missing]
            for future in as_completed(futures):
                fdid, blp, (error, is_encrypted, detail) = future.result()
                if is_encrypted:
                    encrypted.append({"fdid": fdid, "detail": detail})
                    continue
                if error:
                    failures.append({"fdid": fdid, "error": error})
                    continue
                pending.append((blp, _png_path(icons_dir, fdid)))
                if len(pending) >= DECODE_BATCH:
                    flush(pending)
        if pending:
            flush(pending)

    summary = _summary(resolver, icons_dir, icons,
                       encrypted=[row["fdid"] for row in encrypted])
    summary.update({
        "attempted": len(missing),
        "extracted": extracted,
        "skipped_existing": skipped,
        "encrypted": encrypted,
        "failed": failures,
        "seconds": round(time.monotonic() - started, 1),
    })
    _write_source(resolver, icons_dir, summary)
    return summary


def _write_source(resolver, icons_dir: Path, summary: dict) -> None:
    """Keep the cache's provenance next to the art it describes."""
    product = "wowf"
    build_record = resolver.build_dir / "source.json"
    if build_record.is_file():
        try:
            product = json.loads(build_record.read_text(encoding="utf-8")).get(
                "product") or product
        except (OSError, ValueError):
            pass
    record = {
        "product": product,
        "build": resolver.build,
        "from": str(CLIENT),
        "tables": ["Item"],
        "decoder": f"{DECODER_VERSION} (MIT), decoded by icons/decode_blp.js",
        "licence": "Blizzard art, display-only: extracted from the client, never "
                   "committed, never redistributed",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "items_resolved": summary.get("items_resolved"),
        "items_unresolved": summary.get("items_unresolved"),
        "distinct_icons": summary.get("distinct_icons"),
        "pngs_on_disk": summary.get("pngs_on_disk"),
        "encrypted": sorted(row["fdid"] for row in summary.get("encrypted") or []),
        "encrypted_note": "icon chunks the client serves from TACT-encrypted "
                          "sections: this install has no key, so no PNG exists "
                          "and the site draws its placeholder",
    }
    (icons_dir / "source.json").write_text(json.dumps(record, indent=2) + "\n",
                                           encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Extract the client's item icons (BLP -> PNG) into the "
                    "client-derived cache.")
    ap.add_argument("--build",
                    help="client build, full (1.60.1.71139) or as a dump records it (71139)")
    ap.add_argument("--tables-root", help="override the client-tables directory")
    ap.add_argument("--export", action="store_true", help="extract the missing icons")
    ap.add_argument("--check", action="store_true",
                    help="exit 1 when an icon the tables name has no PNG")
    ap.add_argument("--stats", action="store_true", help="what the tables and cache hold")
    ap.add_argument("--jobs", type=int, default=DEFAULT_JOBS,
                    help=f"parallel forge calls (default {DEFAULT_JOBS})")
    ap.add_argument("--limit", type=int, help="stop after this many missing icons")
    ap.add_argument("--fdid", type=int, action="append", default=[],
                    help="extract this icon only (repeatable)")
    ap.add_argument("--forge", help="path to the forge binary (else FORGE or PATH)")
    ap.add_argument("--defs", help="WoWDBDefs checkout for forge (else WOWDBDEFS)")
    args = ap.parse_args(argv)

    tables_root = Path(args.tables_root).expanduser() if args.tables_root else TABLES_ROOT
    try:
        resolver, icons_dir, icons = _resolve(args.build, tables_root)
    except (client_items.ItemTableError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.export:
        try:
            summary = export_icons(resolver, icons_dir, icons, args.jobs,
                                   args.forge, args.defs, args.fdid, args.limit)
        except ToolMissing as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 3
        except (client_items.ItemTableError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        print(json.dumps({"ok": not summary["failed"], **summary}, indent=2))
        return 1 if summary["failed"] else 0

    summary = _summary(resolver, icons_dir, icons)
    if args.check:
        print(json.dumps({**summary, "ok": not summary["pngs_missing"]}, indent=2))
        return 1 if summary["pngs_missing"] else 0
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
