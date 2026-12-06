#!/usr/bin/env python3
"""census.py — how many renders would a backfill actually be?

README quotes four numbers and this is the tool that produced them. Run it
rather than trusting the paragraph:

    python3 lab/models/census.py            # counts, exit 0
    python3 lab/models/census.py --json     # same numbers, machine-readable

It reads the client tables `spike.py` already exported into `cache/tables/` and
the `models` table the site serves item pages from. No client is opened for
reading here, no render happens, no network is touched: this is arithmetic over
two tables that already exist on disk.

Exit 2 with a named gap when a table is missing, because "0 rows" and "the file
is not there" must not print the same.

The distinction that matters, and the reason this is a script:

    item rows in `models`       the thing a page count suggests is the work
    distinct display ids        what a render is keyed by
    display ids with a model    what can be drawn at all (armour has no M2)
    distinct M2 file data ids   what actually has to be fetched and is shared

Four items share one model, so keying the cache by model is four times cheaper
than keying it by display id — and neither equals the row count.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parent
DEFAULT_TABLES = LAB / "cache" / "tables"
DEFAULT_ITEMS = Path(os.environ.get(
    "NOTTHOTT_CLIENT_ITEMS",
    Path.home() / "notthott" / "wow-sync" / "databases" / "polestar" / "data"
    / "sources" / "client-tables" / "1.60.1.71139" / "client_items.sqlite3"))


def rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", errors="replace") as fh:
        return list(csv.DictReader(fh))


def need(path: Path, what: str) -> Path:
    if not path.is_file():
        raise SystemExit(f"census: {what} is not at {path} — export it with "
                         f"`python3 lab/models/spike.py`, or pass --{what}")
    return path


def item_counts(tables: Path, items_db: Path) -> dict:
    conn = sqlite3.connect(f"file:{items_db}?mode=ro", uri=True)
    pairs = conn.execute("select item_id, display_id from models").fetchall()
    conn.close()
    display = {str(d) for _, d in pairs}
    info = {r["ID"]: r for r in rows(tables / "ItemDisplayInfo.csv") if r["ID"] in display}
    with_model = [r for r in info.values()
                  if (r.get("ModelResourcesID_0") or "0").strip() not in ("0", "")]
    resources = {(r.get("ModelResourcesID_0") or "").strip() for r in with_model}
    files: dict[str, int] = {}
    for r in rows(tables / "ModelFileData.csv"):
        res = (r.get("ModelResourcesID") or "").strip()
        if res in resources:
            files[res] = files.get(res, 0) + 1
    return {
        "item_rows": len(pairs),
        "item_display_ids": len(display),
        "item_display_ids_missing_info": len(display) - len(info),
        "item_display_ids_with_model": len(with_model),
        "item_model_resources": len(resources),
        "item_resources_one_file": sum(1 for r in resources if files.get(r) == 1),
        "item_resources_many_files": sum(1 for r in resources if files.get(r, 0) > 1),
        "item_resources_no_file": sum(1 for r in resources if not files.get(r)),
        "item_model_candidate_files": sum(files.values()),
        "item_display_ids_per_model": round(len(with_model) / len(resources), 2) if resources else None,
    }


def creature_counts(tables: Path) -> dict:
    models = {r["ID"]: r for r in rows(tables / "CreatureModelData.csv")}
    displays = rows(tables / "CreatureDisplayInfo.csv")
    fdids = {models[r["ModelID"]]["FileDataID"]
             for r in displays if (r.get("ModelID") or "0").strip() in models}
    return {
        "creature_displays": len(displays),
        "creature_displays_missing_model": sum(
            1 for r in displays if (r.get("ModelID") or "0").strip() not in models),
        "creature_m2_file_data_ids": len(fdids),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables", default=str(DEFAULT_TABLES))
    ap.add_argument("--items", default=str(DEFAULT_ITEMS),
                    help="client_items.sqlite3 holding the `models` table")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    tables, items_db = Path(args.tables), Path(args.items)
    need(tables / "ItemDisplayInfo.csv", "tables")
    need(tables / "ModelFileData.csv", "tables")
    need(tables / "CreatureDisplayInfo.csv", "tables")
    need(tables / "CreatureModelData.csv", "tables")
    need(items_db, "items")

    counts = {**item_counts(tables, items_db), **creature_counts(tables)}
    if args.json:
        print(json.dumps(counts, indent=2, sort_keys=True))
        return 0
    for key, value in counts.items():
        print(f"{key:34} {value if value is not None else 'n/a'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
