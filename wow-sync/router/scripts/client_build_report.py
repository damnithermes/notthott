#!/usr/bin/env python3
"""Diff two builds' client exports and say whether the new one may be promoted.

The watcher (`client_build_probe.py`) only proves a build id moved. This is the
report written *before* anything rebuilds, from the two export directories the
extractor writes:

    wow-sync/databases/polestar/data/sources/client-tables/<build>/

Per table it reports rows added, removed and renamed, the price movements
(ItemSparse `SellPrice`/`BuyPrice`) and the XP movements (`QuestXP` difficulty
columns), and it counts the TACT-encrypted sections and the zero-filled rows
each `source.json` names. Then it names every knowledge-base id the new client
no longer has — ids that were readable in the old export and are gone from the
new one — because those are the rows that would become a dead link a week
later.

The encrypted count is the canary. In 71139, ItemSparse has 15 encrypted BLTE
sections and 89 rows that read back zero-filled (the install has no TACT key
and the manifest's `KeyRing` is empty). A build that *grows* that count has
rotated its keys: the rows it hides are silence, not absence, so the report
files a gap and refuses promotion. Reading silence as data is the failure this
whole card exists to prevent.

`promote` is true only when nothing is a gap. Exit codes:

    0   report written, promotable
    10  report written, a gap — do not promote
    20  inputs unreadable (a report that cannot be written is not a verdict)

No clock in the report: two runs over the same two directories write identical
bytes, so a diff of the report is a diff of the builds.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parents[3])
TABLES_ROOT = ROOT / "wow-sync/databases/polestar/data/sources/client-tables"
KB_SYSTEM = ROOT / "wow-sync/databases/recipes/wow-forever-db"

# The export table that answers the knowledge base's own table. Only these two
# have a row-for-row authority relationship; the rest are reference tables the
# read model does not build rows from.
TABLE_DB = {"ItemSparse": "items", "Item": "items", "QuestV2": "quests"}
# Which columns move a number a page quotes. Explicit, because a generic
# "any numeric column changed" report would bury a price under block flags.
PRICE_COLUMNS = ("SellPrice", "BuyPrice")
XP_PREFIX = "Difficulty_"
NAME_COLUMNS = ("Display_lang", "Name_lang", "Name", "name", "Title_lang")
ID_COLUMNS = ("ID", "Id", "id")
MAX_LISTED = 500  # markdown rows per section; report.json carries every id

SKIPPED = re.compile(r"(\d+) records? skipped")
SECTION = re.compile(r"^(.+?): section \d+: encrypted with TACT key")


class ReportError(RuntimeError):
    """An input a report cannot be written from."""


def header_of(path: Path) -> list:
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as handle:
        return next(csv.reader(handle), [])


def read_table(path: Path, columns=None) -> dict:
    """id -> {column: value} for one export, with its header.

    Only the columns a diff needs are kept: ItemSparse is 19k rows by 100
    columns, and holding every one of them would be several hundred MB for a
    report that quotes six.
    """
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        id_column = next((c for c in ID_COLUMNS if c in header), None)
        if id_column is None:
            raise ReportError(f"{path.name}: no id column in {header[:6]}...")
        wanted = [c for c in (columns or []) if c in header]
        rows = {}
        duplicates = 0
        for row in reader:
            raw = (row.get(id_column) or "").strip()
            if not raw.isdigit():
                continue
            ident = int(raw)
            record = {}
            for column in wanted:
                record[column] = (row.get(column) or "").strip()
            if ident in rows:
                duplicates += 1
            rows[ident] = record
    return {"header": header, "id_column": id_column, "rows": rows,
            "duplicates": duplicates, "path": str(path)}


def columns_for(table: str, header) -> list:
    name = next((c for c in NAME_COLUMNS if c in header), None)
    columns = ([name] if name else []) + [c for c in PRICE_COLUMNS if c in header]
    if table == "QuestXP":
        columns += [c for c in header if c.startswith(XP_PREFIX)]
    columns += [c for c in header if c.startswith("RewardXP")]
    return sorted(set(columns), key=header.index)


def _number(value):
    text = (value or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return None


def encrypted_counts(build_dir: Path) -> dict:
    """table -> {sections, rows, keys} from the export's own source.json.

    `sections` counts the BLTE sections the export refused, `rows` sums the
    records it says they held. That pair is the canary: it is measured by the
    extractor against the real chunks, so a report cannot invent it.
    """
    path = Path(build_dir) / "source.json"
    counts = {}
    if not path.is_file():
        return counts
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return counts
    for note in record.get("notes") or []:
        text = str(note)
        section = SECTION.search(text)
        if not section:
            continue
        table = section.group(1)
        entry = counts.setdefault(table, {"sections": 0, "rows": 0, "keys": []})
        entry["sections"] += 1
        skipped = SKIPPED.search(text)
        if skipped:
            entry["rows"] += int(skipped.group(1))
        for key in re.findall(r"\b[0-9A-F]{16}\b", text):
            if key not in entry["keys"]:
                entry["keys"].append(key)
    return counts


def diff_tables(old_dir: Path, new_dir: Path) -> tuple:
    """(tables, movements, missing) between two export directories."""
    old_files = {p.stem: p for p in Path(old_dir).glob("*.csv")}
    new_files = {p.stem: p for p in Path(new_dir).glob("*.csv")}
    tables, movements = {}, []
    missing = sorted(set(old_files) - set(new_files))
    for table in sorted(set(old_files) & set(new_files)):
        probe_old = {"header": header_of(old_files[table])}
        columns = columns_for(table, probe_old["header"])
        old = read_table(old_files[table], columns)
        new = read_table(new_files[table], columns)
        names = [c for c in columns if c in NAME_COLUMNS]
        added = sorted(set(new["rows"]) - set(old["rows"]))
        removed = sorted(set(old["rows"]) - set(new["rows"]))
        renamed = []
        for ident in sorted(set(old["rows"]) & set(new["rows"])):
            for column in names:
                before = old["rows"][ident].get(column, "")
                after = new["rows"][ident].get(column, "")
                if before and after and before != after:
                    renamed.append({"id": ident, "column": column,
                                    "from": before, "to": after})
        for column in columns:
            if column in names:
                continue
            for ident in sorted(set(old["rows"]) & set(new["rows"])):
                before = _number(old["rows"][ident].get(column))
                after = _number(new["rows"][ident].get(column))
                if before is None or after is None or before == after:
                    continue
                movements.append({
                    "table": table, "id": ident, "column": column,
                    "name": old["rows"][ident].get(names[0], "") if names else "",
                    "before": before, "after": after, "delta": after - before,
                })
        tables[table] = {
            "rows_old": len(old["rows"]), "rows_new": len(new["rows"]),
            "added": added, "removed": removed, "renamed": renamed,
            "duplicate_ids_old": old["duplicates"],
            "duplicate_ids_new": new["duplicates"],
            "columns_compared": columns,
        }
    return tables, movements, missing


def kb_ids(kb, table: str) -> set:
    """Every id the knowledge base holds for `table`, or an empty set."""
    path = Path(kb)
    if not path.is_file():
        return set()
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            return {int(row[0]) for row in con.execute(f"SELECT id FROM {table}")}
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError):
        return set()


def gone_from_client(old_dir: Path, new_dir: Path, kb) -> dict:
    """DB ids that were in the old export and are absent from the new one.

    This is the only shape that can honestly be called *gone*. An id that was
    never in the client table is the client saying nothing about it, not a
    removal; an id hidden by a newly encrypted section shows up as a grown
    encrypted count, which is its own gap.
    """
    old_files = {p.stem: p for p in Path(old_dir).glob("*.csv")}
    new_files = {p.stem: p for p in Path(new_dir).glob("*.csv")}
    report = {}
    for table in sorted(TABLE_DB):
        if table not in old_files or table not in new_files:
            continue
        old = read_table(old_files[table], [])
        new = read_table(new_files[table], [])
        removed = set(old["rows"]) - set(new["rows"])
        db = kb_ids(kb, TABLE_DB[table]) if kb else set()
        report[table] = {
            "db_table": TABLE_DB[table],
            "removed_from_client": sorted(removed),
            "in_db_no_longer_in_client": sorted(removed & db) if db else [],
            "db_rows": len(db),
            "db_rows_not_in_old_client": sorted(db - set(old["rows"]))[:MAX_LISTED]
            if db else [],
            "db_rows_not_in_old_client_total": len(db - set(old["rows"])) if db else 0,
        }
    return report


def build_report(old_dir: Path, new_dir: Path, kb=None) -> dict:
    """The whole change document. Pure: two runs write identical bytes."""
    for directory in (old_dir, new_dir):
        if not Path(directory).is_dir():
            raise ReportError(f"no export directory at {directory}")
    tables, movements, missing = diff_tables(old_dir, new_dir)
    old_encrypted = encrypted_counts(old_dir)
    new_encrypted = encrypted_counts(new_dir)
    gone = gone_from_client(old_dir, new_dir, kb) if kb else {}

    gaps = []
    if not tables:
        gaps.append("no_shared_tables")
    for table in missing:
        gaps.append(f"table_missing:{table}")
    for table in sorted(set(old_encrypted) | set(new_encrypted)):
        before = old_encrypted.get(table, {"sections": 0, "rows": 0})
        after = new_encrypted.get(table, {"sections": 0, "rows": 0})
        if after["sections"] > before["sections"] or after["rows"] > before["rows"]:
            gaps.append(f"encrypted_rows_grew:{table}")
    for table, entry in tables.items():
        if not entry["removed"]:
            continue
        checked = (gone.get(table) or {})
        if not checked.get("db_rows"):
            # No knowledge base evidence to check against: a vanished row is
            # unproven, and an unproven removal is not something to promote
            # past.
            gaps.append(f"client_rows_removed:{table}")
        elif checked.get("in_db_no_longer_in_client"):
            gaps.append(f"db_rows_removed:{table}")

    prices = [m for m in movements if m["column"] in PRICE_COLUMNS]
    xps = [m for m in movements if m["column"].startswith(XP_PREFIX)
           or m["column"].startswith("RewardXP")]
    return {
        "old_build": Path(old_dir).name,
        "new_build": Path(new_dir).name,
        "tables": tables,
        "price_movements": prices,
        "xp_movements": xps,
        "other_movements": [m for m in movements
                            if m not in prices and m not in xps],
        "encrypted": {
            "old": old_encrypted, "new": new_encrypted,
            "grew": [g.split(":", 1)[1] for g in gaps if g.startswith("encrypted_rows_grew:")],
        },
        "db_ids_gone": gone,
        "gaps": gaps,
        "promote": not gaps,
    }


def total(tables: dict, key: str) -> int:
    return sum(len(entry[key]) for entry in tables.values())


def render_markdown(report: dict) -> str:
    old, new = report["old_build"], report["new_build"]
    lines = [f"# Client build change report: {old} -> {new}", ""]
    verdict = ("**CLEAN DIFF** — no report-level gap; promotion still needs the KB on "
               "the new build and green read-model gates" if report["promote"]
               else "**NO PROMOTION**" + (f" — gaps: {', '.join(report['gaps'])}"
                                          if report["gaps"] else ""))
    lines.append(verdict)
    lines += ["", "## Tables", "",
              "| table | rows old | rows new | added | removed | renamed |",
              "|---|---|---|---|---|---|"]
    for table, entry in sorted(report["tables"].items()):
        lines.append(f"| `{table}` | {entry['rows_old']} | {entry['rows_new']} | "
                     f"{len(entry['added'])} | {len(entry['removed'])} | "
                     f"{len(entry['renamed'])} |")
    lines.append("")
    for table, entry in sorted(report["tables"].items()):
        for label, key in (("added", "added"), ("removed", "removed")):
            ids = entry[key]
            if ids:
                shown = ", ".join(str(i) for i in ids[:MAX_LISTED])
                more = len(ids) - MAX_LISTED
                lines.append(f"- `{table}` {label}: {shown}"
                             + (f" … and {more} more in report.json" if more > 0 else ""))
        for row in entry["renamed"][:MAX_LISTED]:
            lines.append(f"- `{table}` renamed {row['id']}: "
                         f"{row['from']!r} -> {row['to']!r}")
        if len(entry["renamed"]) > MAX_LISTED:
            lines.append(f"- `{table}` renamed: … and "
                         f"{len(entry['renamed']) - MAX_LISTED} more in report.json")

    lines += ["", "## Price movements", ""]
    if report["price_movements"]:
        for move in report["price_movements"][:MAX_LISTED]:
            lines.append(f"- `{move['table']}` {move['id']} {move['name']!r} "
                         f"{move['column']}: {move['before']} -> {move['after']} "
                         f"({move['delta']:+d})")
    else:
        lines.append("- none")

    lines += ["", "## XP movements", ""]
    if report["xp_movements"]:
        for move in report["xp_movements"][:MAX_LISTED]:
            lines.append(f"- `{move['table']}` {move['id']} {move['column']}: "
                         f"{move['before']} -> {move['after']} ({move['delta']:+d})")
    else:
        lines.append("- none")

    lines += ["", "## TACT-encrypted chunks", ""]
    tables = sorted(set(report["encrypted"]["old"]) | set(report["encrypted"]["new"]))
    if not tables:
        lines.append("- none recorded in either build's `source.json`")
    for table in tables:
        before = report["encrypted"]["old"].get(table, {"sections": 0, "rows": 0})
        after = report["encrypted"]["new"].get(table, {"sections": 0, "rows": 0})
        state = "GROWN" if table in report["encrypted"]["grew"] else "same"
        lines.append(f"- `{table}`: {before['sections']} chunks / {before['rows']} rows "
                     f"-> {after['sections']} chunks / {after['rows']} rows ({state})")

    lines += ["", "## DB ids the new build no longer has", ""]
    if not report["db_ids_gone"]:
        removed = total(report["tables"], "removed")
        lines.append(f"- not compared (no knowledge base given); "
                     f"{removed} client row(s) went from readable to absent, "
                     f"which is a gap until a KB says whether they are still served")
    for table, entry in sorted(report["db_ids_gone"].items()):
        ids = entry["in_db_no_longer_in_client"]
        lines.append(f"- `{table}` -> `{entry['db_table']}`: {len(ids)} of "
                     f"{entry['db_rows']} DB rows went from readable to absent")
        for ident in ids[:MAX_LISTED]:
            lines.append(f"  - {ident}")
        if len(ids) > MAX_LISTED:
            lines.append(f"  - … and {len(ids) - MAX_LISTED} more in report.json")
        lines.append(f"- `{table}`: {entry['db_rows_not_in_old_client_total']} DB ids "
                     f"never had a row in the old client table (not a removal)")
    lines.append("")
    return "\n".join(lines)


def write_report(report: dict, out=None) -> tuple:
    """Write report.json and report.md; returns (json_path, md_path)."""
    if out is None:
        raise ReportError("no output directory")
    out = Path(out)
    if out.suffix in (".json", ".md"):
        stem = out.with_suffix("")
        json_path, md_path = stem.with_suffix(".json"), stem.with_suffix(".md")
    else:
        out.mkdir(parents=True, exist_ok=True)
        json_path, md_path = out / "change-report.json", out / "change-report.md"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    md_path.write_text(render_markdown(report) + "\n", encoding="utf-8")
    return json_path, md_path


def summary_line(report: dict) -> str:
    tables = report["tables"]
    encrypted = report["encrypted"]["new"]
    old_encrypted = report["encrypted"]["old"]
    chunks = sum(v["sections"] for v in encrypted.values())
    rows = sum(v["rows"] for v in encrypted.values())
    old_chunks = sum(v["sections"] for v in old_encrypted.values())
    old_rows = sum(v["rows"] for v in old_encrypted.values())
    gone = sum(len(v["in_db_no_longer_in_client"]) for v in report["db_ids_gone"].values())
    verdict = "promotable=yes" if report["promote"] else \
        f"promotable=no ({', '.join(report['gaps'])})"
    return (f"CLIENT BUILD REPORT {report['old_build']} -> {report['new_build']}: "
            f"+{total(tables, 'added')}/-{total(tables, 'removed')}/"
            f"~{total(tables, 'renamed')} rows, "
            f"prices {len(report['price_movements'])}, xp {len(report['xp_movements'])}, "
            f"encrypted {old_chunks} chunks/{old_rows} rows -> {chunks}/{rows}, "
            f"db ids gone {gone}, {verdict}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Diff two client export directories into a promotion report.")
    ap.add_argument("--old", required=False, help="old build's export directory")
    ap.add_argument("--new", required=False, help="new build's export directory")
    ap.add_argument("--kb", help="knowledge base for the 'DB ids gone' section")
    ap.add_argument("--out", help="directory (or path prefix) for report.json/.md")
    ap.add_argument("--json", action="store_true", help="print the document")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.old or not args.new:
        ap.error("--old and --new are required (or --self-test)")

    kb = args.kb if args.kb else (KB_SYSTEM / "wow_forever.db")
    try:
        report = build_report(Path(args.old), Path(args.new),
                              kb if Path(kb).is_file() else None)
        out = args.out or args.new
        json_path, md_path = write_report(report, out)
    except (ReportError, OSError) as exc:
        print(f"CLIENT BUILD REPORT FAILED: {exc}", file=sys.stderr)
        return 20
    print(summary_line(report))
    print(f"report: {md_path} (json: {json_path})")
    if args.json:
        print(json.dumps(report, sort_keys=True))
    return 0 if report["promote"] else 10


# ---------------------------------------------------------------------- self-test

OLD_SPARSE = """ID,Display_lang,OverallQualityID,ItemLevel,SellPrice,BuyPrice
1,Copper Cog,1,5,100,400
2,Silver Spring,2,12,200,800
3,Gold Gear,3,20,300,1200
"""
NEW_SPARSE = """ID,Display_lang,OverallQualityID,ItemLevel,SellPrice,BuyPrice
1,Copper Cog,1,5,150,400
2,Silver Sprung,2,12,200,800
4,Mithril Motor,4,40,900,3600
"""
ITEM_CSV = """ID,ClassID,SubclassID,Material,InventoryType,SheatheType,ItemPetFoodID,Sound_override_subclassID,IconFileDataID,ItemGroupSoundsID
{rows}
"""
OLD_QUESTXP = """ID,Difficulty_0,Difficulty_1
10,100,200
11,150,300
"""
NEW_QUESTXP = """ID,Difficulty_0,Difficulty_1
10,100,250
11,150,300
"""


def _source_json(sections: int, rows: int) -> str:
    notes = [f"ItemSparse: section {n + 1}: encrypted with TACT key "
             f"{'ABCDEF0123456789' if n == 0 else f'{n:016X}'} (no key here); "
             f"{rows if n == 0 else 1} records skipped" for n in range(sections)]
    return json.dumps({"product": "wowf", "build": "x", "tables": ["ItemSparse"],
                       "notes": notes}, indent=2)


def _write_build(directory: Path, sparse: str, quest_xp: str, sections: int, rows: int):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "ItemSparse.csv").write_text(sparse, encoding="utf-8")
    item_ids = "\n".join(str(i) for i in range(1, 5))
    (directory / "Item.csv").write_text(ITEM_CSV.format(rows=item_ids), encoding="utf-8")
    (directory / "QuestXP.csv").write_text(quest_xp, encoding="utf-8")
    (directory / "source.json").write_text(_source_json(sections, rows), encoding="utf-8")


def _tiny_kb(path: Path):
    con = sqlite3.connect(path)
    try:
        con.executescript("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);"
                          "CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT);"
                          "CREATE TABLE quests(id INTEGER PRIMARY KEY, name TEXT);")
        con.execute("INSERT INTO meta VALUES('build', '71139')")
        con.executemany("INSERT INTO items VALUES(?,?)",
                        [(1, "Copper Cog"), (2, "Silver Spring"), (3, "Gold Gear")])
        con.execute("INSERT INTO quests VALUES(10, 'Ten')")
        con.commit()
    finally:
        con.close()


def self_test() -> int:
    failures = []

    def check(name, condition, detail=""):
        if condition:
            print(f"PASS {name}")
        else:
            print(f"FAIL {name}" + (f": {detail}" if detail else ""))
            failures.append(name)

    with tempfile.TemporaryDirectory(prefix="client-build-report-") as tmp:
        tmp = Path(tmp)
        old, new = tmp / "1.60.1.71139", tmp / "1.60.1.71140"
        _write_build(old, OLD_SPARSE, OLD_QUESTXP, 15, 89)
        _write_build(new, NEW_SPARSE, NEW_QUESTXP, 15, 89)
        kb = tmp / "wow_forever.db"
        _tiny_kb(kb)

        report = build_report(old, new, kb)
        sparse = report["tables"]["ItemSparse"]
        check("added-rows", sparse["added"] == [4], str(sparse["added"]))
        check("removed-rows", sparse["removed"] == [3], str(sparse["removed"]))
        check("renamed-rows",
              [(r["id"], r["from"], r["to"]) for r in sparse["renamed"]]
              == [(2, "Silver Spring", "Silver Sprung")], str(sparse["renamed"]))
        check("price-movement",
              [(m["id"], m["before"], m["after"]) for m in report["price_movements"]]
              == [(1, 100, 150)], str(report["price_movements"]))
        check("xp-movement",
              [(m["id"], m["column"], m["before"], m["after"])
               for m in report["xp_movements"]] == [(10, "Difficulty_1", 200, 250)],
              str(report["xp_movements"]))
        check("encrypted-unchanged", report["encrypted"]["grew"] == [])
        check("db-id-gone", report["db_ids_gone"]["ItemSparse"]
              ["in_db_no_longer_in_client"] == [3], str(report["db_ids_gone"]))
        check("report-not-promotable-on-removal", report["promote"] is False,
              str(report["gaps"]))
        check("removal-names-the-gap", "db_rows_removed:ItemSparse" in report["gaps"],
              str(report["gaps"]))
        no_kb = build_report(old, new, None)
        check("removal-without-kb-is-still-a-gap",
              "client_rows_removed:ItemSparse" in no_kb["gaps"], str(no_kb["gaps"]))
        check("removal-without-kb-does-not-promote", no_kb["promote"] is False)

        # Determinism: the same two directories render identical bytes.
        first = render_markdown(report)
        check("report-is-deterministic", first == render_markdown(build_report(old, new, kb)))
        check("no-clock-in-report", not re.search(r"\d{4}-\d\d-\d\dT\d\d:", first))

        # A clean pair, where nothing was removed, is promotable.
        clean = tmp / "1.60.1.71141"
        _write_build(clean, OLD_SPARSE.replace("Gold Gear", "Gold Gears"),
                     OLD_QUESTXP, 15, 89)
        clean_report = build_report(old, clean, kb)
        check("clean-pair-promotes", clean_report["promote"] is True,
              str(clean_report["gaps"]))

        # The canary: a grown encrypted count blocks promotion even when no row
        # looks removed, because the hidden rows are silence.
        grown = tmp / "1.60.1.71142"
        _write_build(grown, OLD_SPARSE, OLD_QUESTXP, 16, 152)
        grown_report = build_report(old, grown, kb)
        check("grown-encryption-is-a-gap",
              "encrypted_rows_grew:ItemSparse" in grown_report["gaps"],
              str(grown_report["gaps"]))
        check("grown-encryption-blocks-promotion", grown_report["promote"] is False)
        check("grown-encryption-names-the-table",
              grown_report["encrypted"]["grew"] == ["ItemSparse"])

        # A vanished table is a gap, never a silently smaller report.
        partial = tmp / "1.60.1.71143"
        _write_build(partial, OLD_SPARSE, OLD_QUESTXP, 15, 89)
        (partial / "QuestXP.csv").unlink()
        missing_report = build_report(old, partial, kb)
        check("missing-table-is-a-gap", "table_missing:QuestXP" in missing_report["gaps"],
              str(missing_report["gaps"]))

        # Writes land where asked, and the CLI exit code is the verdict.
        json_path, md_path = write_report(grown_report, tmp / "out")
        check("report-written", json_path.is_file() and md_path.is_file())
        check("markdown-names-the-canary", "GROWN" in md_path.read_text(encoding="utf-8"))

        cli = Path(__file__).resolve()
        run = subprocess.run(
            [sys.executable, str(cli), "--old", str(old), "--new", str(new),
             "--kb", str(kb), "--out", str(tmp / "cli")],
            capture_output=True, text=True)
        check("cli-gap-exit-10", run.returncode == 10, run.stderr.strip())
        check("cli-prints-summary", "CLIENT BUILD REPORT" in run.stdout, run.stdout)
        run = __import__("subprocess").run(
            [sys.executable, str(cli), "--old", str(old), "--new", str(tmp / "nope"),
             "--out", str(tmp / "cli2")], capture_output=True, text=True)
        check("cli-unreadable-exit-20", run.returncode == 20, run.stdout)

        # The gap check must go red when the comparison is blinded: same
        # directories, no growth, is not a gap.
        same = build_report(old, old, kb)
        check("canary-same-build-has-no-gap",
              "encrypted_rows_grew:ItemSparse" not in same["gaps"], str(same["gaps"]))

    print(f"client_build_report: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
