#!/usr/bin/env python3
"""Diff the profession database's reagent chain against the client's own tables.

`wow_forever.db` carries `recipes` (spell id, profession, output) and
`recipe_reagents` (item id, count per slot). Its builder reads a third-party
DB2 mirror of the same client tables. This tool answers the question the card
asks instead of trusting that: what does the installed client's own
`SpellReagents` table say the craft consumes, and where does it disagree with
the database?

What it reads, all keyed by build:

    wow-sync/databases/polestar/data/sources/client-tables/<build>/SpellReagents.csv
    wow-sync/databases/polestar/data/sources/client-tables/<build>/SkillLine.csv       (optional)
    wow-sync/databases/polestar/data/sources/client-tables/<build>/SkillLineAbility.csv (optional)
    wow-sync/databases/polestar/data/sources/client-tables/<build>/SpellEffect.csv     (optional)

and from the profession database:

    wow-sync/databases/recipes/wow-forever-db/wow_forever.db       recipes, recipe_reagents
    wow-sync/databases/recipes/wow-forever-db/verified_recipes.db  Wowhead-verified recipes

Reagent ids are printed with their names from `client_items` (ItemSparse), and
an id the item table cannot answer is printed as `unresolved (client)` -- never
substituted from the database's own `item_name` column, which is what is being
checked.

Counts, not vibes. The document reports how many recipes agree, how many
disagree (with both chains), how many the client has no row for, and how many
reagent-bearing client spells have no database recipe at all, split by why.

Usage:

    profession_reagent_diff.py                 # human summary
    profession_reagent_diff.py --document      # one JSON object (the contract)
    profession_reagent_diff.py --report out.md # write the markdown report
    profession_reagent_diff.py --export        # export SpellReagents + SkillLine first
                                               # (forge: --forge, FORGE, or PATH; defs: --defs or WOWDBDEFS)

Exit codes: 0 the chains agree, 1 a divergence was found, 3 the client tables
cannot be read, 2 any other error. A divergence is reported, never written
back: the database is the thing under test.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client_items

ROOT = Path(os.environ.get("NOTTHOTT_HOME")
            or Path(__file__).resolve().parents[3])
DB_DEFAULT = ROOT / "wow-sync/databases/recipes/wow-forever-db/wow_forever.db"
VERIFIED_DEFAULT = DB_DEFAULT.with_name("verified_recipes.db")
# The mirror `build_recipe_index.py` downloads from; compared only when present.
WAGO_CACHE = Path.home() / ".hermes/cache/wow-tools/db2"

# Columns the comparison depends on, confirmed from the 1.60.1.71139 export.
REQUIRED = ("ID", "SpellID", "Reagent_0", "ReagentCount_0")
SLOTS = 8


def _int(value):
    try:
        text = str(value or "").strip()
        return int(text) if text else 0
    except ValueError:
        return 0


def encrypted_rows(build_dir: Path, table: str) -> int:
    """Rows the client export skipped because a BLTE chunk is TACT-encrypted."""
    path = Path(build_dir) / "source.json"
    if not path.is_file():
        return 0
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    total = 0
    for note in record.get("notes") or []:
        if not str(note).startswith(table + ":"):
            continue
        match = re.search(r"(\d+) records? skipped", str(note))
        if match:
            total += int(match.group(1))
    return total


def read_client(build_dir: Path) -> tuple:
    """spell id -> [(item id, count)], plus what the export itself concealed."""
    path = Path(build_dir) / "SpellReagents.csv"
    if not path.is_file():
        raise client_items.ItemTableError(f"no SpellReagents.csv in {build_dir}")
    spells = {}
    rows = 0
    max_slots = 0
    with path.open(encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        missing = [c for c in REQUIRED if c not in header]
        if missing:
            raise client_items.ItemTableError(
                f"{path.name} lacks column(s) {', '.join(missing)}")
        for row in reader:
            rows += 1
            pairs = [(_int(row.get(f"Reagent_{n}")), _int(row.get(f"ReagentCount_{n}")))
                     for n in range(SLOTS)]
            pairs = [(item, count) for item, count in pairs if item]
            max_slots = max(max_slots, len(pairs))
            spells[_int(row.get("SpellID"))] = pairs
    return spells, {
        "rows": rows,
        "spells_with_reagents": sum(1 for pairs in spells.values() if pairs),
        "max_slots_used": max_slots,
        "encrypted_rows_skipped": encrypted_rows(build_dir, "SpellReagents"),
        "path": str(path),
    }


def read_db(path: Path) -> tuple:
    """spell id -> recipe row with its reagent chain, in slot order."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        recipes = {}
        for spell_id, name, profession, out_id, out_count in con.execute(
                "SELECT spell_id, name, profession, output_item_id, output_count FROM recipes"):
            recipes[int(spell_id)] = {
                "spell_id": int(spell_id), "name": name, "profession": profession,
                "output_item_id": out_id, "output_count": out_count, "reagents": [],
            }
        rows = 0
        for spell_id, _slot, item_id, item_name, count in con.execute(
                "SELECT spell_id, slot, item_id, item_name, count FROM recipe_reagents"
                " ORDER BY spell_id, slot"):
            recipe = recipes.get(int(spell_id))
            if recipe is None:
                continue
            recipe["reagents"].append((int(item_id), int(count), item_name))
            rows += 1
        return recipes, {"path": str(path), "recipes": len(recipes), "reagent_rows": rows}
    finally:
        con.close()


def read_verified(path: Path) -> tuple:
    """The Wowhead-verified recipes, when that database exists."""
    if not Path(path).is_file():
        return {}, {"path": str(path), "present": False}
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        recipes = {}
        for key, name, spell_id, out_id, out_count in con.execute(
                "SELECT key, name, spell_id, output_id, output_count FROM recipes"):
            recipes[key] = {"name": name, "spell_id": int(spell_id),
                            "output_item_id": out_id, "output_count": out_count,
                            "reagents": []}
        rows = 0
        for key, item_id, count in con.execute(
                "SELECT recipe_key, item_id, count FROM reagents"):
            if key in recipes:
                recipes[key]["reagents"].append((int(item_id), int(count)))
                rows += 1
        return recipes, {"path": str(path), "present": True,
                         "recipes": len(recipes), "reagent_rows": rows}
    finally:
        con.close()


def read_client_table(build_dir: Path, table: str) -> list:
    path = Path(build_dir) / f"{table}.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", errors="replace", newline="") as fh:
        return list(csv.DictReader(fh))


def created_items(build_dir: Path) -> dict:
    """spell id -> (item id, count) from SpellEffect effect 24, as the builder reads it."""
    outputs = {}
    for row in read_client_table(build_dir, "SpellEffect"):
        if row.get("Effect") != "24":
            continue
        item_id = _int(row.get("EffectItemType"))
        if not item_id:
            continue
        outputs.setdefault(_int(row.get("SpellID")),
                           (item_id, max(1, _int(row.get("EffectBasePointsF")) or 1)))
    return outputs


def profession_of(build_dir: Path) -> dict:
    """spell id -> skill line display name, from SkillLineAbility + SkillLine."""
    names = {_int(row.get("ID")): (row.get("DisplayName_lang") or "").strip()
             for row in read_client_table(build_dir, "SkillLine")}
    abilities = {}
    for row in read_client_table(build_dir, "SkillLineAbility"):
        spell_id = _int(row.get("Spell"))
        if spell_id and spell_id not in abilities:
            abilities[spell_id] = names.get(_int(row.get("SkillLine")))
    return abilities


def compare(client: dict, db_recipes: dict, resolver) -> dict:
    """Count agreement per recipe; keep the divergent chains, named."""
    agree = disagree = missing = 0
    divergences = []
    for spell_id, recipe in sorted(db_recipes.items()):
        client_pairs = client.get(spell_id)
        db_pairs = sorted((item, count) for item, count, _name in recipe["reagents"])
        if not client_pairs:
            missing += 1
            divergences.append({
                "spell_id": spell_id, "name": recipe["name"],
                "profession": recipe["profession"], "kind": "client_has_no_row",
                "db": _named(db_pairs, resolver), "client": [],
            })
            continue
        if sorted(client_pairs) == db_pairs:
            agree += 1
            continue
        disagree += 1
        divergences.append({
            "spell_id": spell_id, "name": recipe["name"],
            "profession": recipe["profession"], "kind": "chains_differ",
            "db": _named(db_pairs, resolver),
            "client": _named(sorted(client_pairs), resolver),
            "db_only": _named(sorted(set(db_pairs) - set(client_pairs)), resolver),
            "client_only": _named(sorted(set(client_pairs) - set(db_pairs)), resolver),
        })
    return {
        "compared": len(db_recipes), "agree": agree, "disagree": disagree,
        "client_has_no_row": missing, "divergences": divergences,
    }


def _named(pairs, resolver) -> list:
    return [{"item_id": item, "count": count, "name": resolver.name(item)}
            for item, count in pairs]


def compare_verified(client: dict, verified: dict, resolver) -> dict:
    agree = disagree = missing = 0
    details = []
    for key, recipe in sorted(verified.items()):
        client_pairs = client.get(recipe["spell_id"])
        db_pairs = sorted(recipe["reagents"])
        if not client_pairs:
            missing += 1
            details.append({"recipe": key, "name": recipe["name"],
                            "kind": "client_has_no_row",
                            "db": _named(db_pairs, resolver), "client": []})
        elif sorted(client_pairs) == db_pairs:
            agree += 1
        else:
            disagree += 1
            details.append({"recipe": key, "name": recipe["name"],
                            "kind": "chains_differ",
                            "db": _named(db_pairs, resolver),
                            "client": _named(sorted(client_pairs), resolver)})
    return {"compared": len(verified), "agree": agree, "disagree": disagree,
            "client_has_no_row": missing, "details": details}


def check_names(db_recipes: dict, resolver) -> dict:
    """Does the database's own item_name match the client's item table?"""
    mismatch, unresolved, cached = [], [], []
    for spell_id, recipe in db_recipes.items():
        for item_id, _count, stored in recipe["reagents"]:
            client_name = resolver.name(item_id)
            if client_name == client_items.MISS:
                unresolved.append({"spell_id": spell_id, "item_id": item_id,
                                   "stored": stored})
            elif stored != client_name:
                mismatch.append({"spell_id": spell_id, "item_id": item_id,
                                 "stored": stored, "client": client_name})
            else:
                cached.append(item_id)
    return {"rows": sum(len(r["reagents"]) for r in db_recipes.values()),
            "matched": len(cached), "mismatched": len(mismatch),
            "unresolved": len(unresolved),
            "mismatches": mismatch[:20], "unresolved_rows": unresolved[:20],
            "known_misses": sorted({row["item_id"] for row in unresolved})}


def check_outputs(client_outputs: dict, db_recipes: dict) -> dict:
    """The other half of the chain: does the craft make what the DB says?"""
    compared = agree = 0
    details = []
    for spell_id, recipe in sorted(db_recipes.items()):
        expected = client_outputs.get(spell_id)
        if expected is None:
            continue
        compared += 1
        actual = (recipe["output_item_id"], recipe["output_count"])
        if actual == expected:
            agree += 1
        else:
            details.append({"spell_id": spell_id, "name": recipe["name"],
                            "db": actual, "client": expected})
    return {"compared": compared, "agree": agree,
            "disagree": compared - agree, "details": details[:20]}


def classify_extras(client: dict, db_recipes: dict, build_dir: Path, limit=12) -> dict:
    """Client spells with reagents but no database recipe, split by why.

    The database builder keeps a spell only when it creates an item (SpellEffect
    effect 24) and its SkillLineAbility names a skill line. Every client spell
    that meets both tests and is still absent would be a real coverage hole, so
    that count is reported separately instead of being folded into a total.
    """
    extras = sorted(set(client) - set(db_recipes))
    outputs = created_items(build_dir)
    profession = profession_of(build_dir)
    reasons = Counter()
    by_profession = Counter()
    unexpected = []
    samples = defaultdict(list)
    for spell_id in extras:
        if not client[spell_id]:
            continue
        skill = profession.get(spell_id)
        if spell_id not in profession:
            reason = "no_skill_line_ability"
        elif not skill:
            reason = "skill_line_unnamed"
        elif skill.startswith("Test "):
            reason = "test_skill_line"
        elif spell_id not in outputs:
            reason = "profession_no_created_item"
            by_profession[skill] += 1
        else:
            reason = "unexpected"
            unexpected.append({"spell_id": spell_id})
            by_profession[skill] += 1
        reasons[reason] += 1
        if len(samples[reason]) < limit:
            samples[reason].append(spell_id)
    spell_names = {_int(row.get("ID")): (row.get("Name_lang") or "").strip()
                   for row in read_client_table(build_dir, "SpellName")}
    return {
        "spells": sum(1 for s in extras if client[s]),
        "reasons": dict(reasons),
        "by_profession": dict(by_profession.most_common()),
        "samples": {k: [{"spell_id": s, "name": spell_names.get(s) or None}
                        for s in v] for k, v in samples.items()},
        "unexpected": unexpected,
        "tables_read": [t for t in ("SpellEffect", "SkillLineAbility", "SkillLine")
                        if (Path(build_dir) / f"{t}.csv").is_file()],
    }


def compare_wago(wago_path: Path, client: dict, db_recipes: dict) -> dict:
    """What the builder's third-party mirror holds that the local export cannot read."""
    if not Path(wago_path).is_file():
        return {"present": False}
    mirror = {}
    with Path(wago_path).open(encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            pairs = [(_int(row.get(f"Reagent_{n}")), _int(row.get(f"ReagentCount_{n}")))
                     for n in range(SLOTS)]
            mirror[_int(row.get("SpellID"))] = [(i, c) for i, c in pairs if i]
    only_mirror = sorted(set(mirror) - set(client))
    only_client = sorted(set(client) - set(mirror))
    differing = [s for s in set(mirror) & set(client)
                 if sorted(mirror[s]) != sorted(client[s])]
    return {
        "present": True, "path": str(wago_path), "spells": len(mirror),
        "only_in_mirror": len(only_mirror), "only_in_client": len(only_client),
        "differing": len(differing),
        "only_in_mirror_that_are_recipes": sorted(set(only_mirror) & set(db_recipes)),
        "only_in_client_that_are_recipes": sorted(set(only_client) & set(db_recipes)),
    }


def build_document(args) -> dict:
    build_dir = client_items.find_build_dir(args.build, Path(args.tables_root))
    if args.export:
        client_items.export_table("SpellReagents", build_dir, args.forge, args.defs)
        client_items.export_table("SkillLine", build_dir, args.forge, args.defs)
    client, client_meta = read_client(build_dir)
    db_recipes, db_meta = read_db(Path(args.db))
    verified, verified_meta = read_verified(Path(args.verified))
    resolver = client_items.ItemResolver.load(build=build_dir.name,
                                              tables_root=Path(args.tables_root))
    output = check_outputs(created_items(build_dir), db_recipes) if \
        (build_dir / "SpellEffect.csv").is_file() else {"compared": 0, "skipped": "no SpellEffect.csv"}
    extras = classify_extras(client, db_recipes, build_dir)
    wago = compare_wago(WAGO_CACHE / build_dir.name / "SpellReagents.csv",
                        client, db_recipes) if args.wago else {"present": False}
    diff = compare(client, db_recipes, resolver)
    return {
        "ok": True,
        "build": build_dir.name,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "client": {**client_meta, "build_dir": str(build_dir)},
        "db": db_meta,
        "diff": diff,
        "names": check_names(db_recipes, resolver),
        "outputs": output,
        "verified": {**verified_meta, **compare_verified(client, verified, resolver)},
        "client_only": extras,
        "wago_mirror": wago,
        "verdict": "clean" if diff["disagree"] == 0 and diff["client_has_no_row"] == 0
                   and compare_verified(client, verified, resolver)["disagree"] == 0
                   and compare_verified(client, verified, resolver)["client_has_no_row"] == 0
                   else "divergent",
    }


def render(doc: dict) -> str:
    client, diff, extras = doc["client"], doc["diff"], doc["client_only"]
    names, outputs, verified = doc["names"], doc["outputs"], doc["verified"]
    lines = [
        f"# Profession reagent chain: client {doc['build']} vs the database",
        "",
        f"Generated {doc['generated_at']} by `wow-sync/router/scripts/profession_reagent_diff.py`.",
        "",
        "## What the build carries",
        "",
        f"- client tables read: `{doc['client']['build_dir']}`",
        f"- SpellReagents: {client['rows']} rows, {client['spells_with_reagents']} spells with reagents,"
        f" {client['max_slots_used']} slots used at most",
        f"- rows the export could not read (TACT-encrypted chunks): {client['encrypted_rows_skipped']}",
        f"- database: {doc['db']['recipes']} recipes, {doc['db']['reagent_rows']} reagent rows"
        f" (`{doc['db']['path']}`)",
        "",
        "## The diff, counted",
        "",
        "| outcome | recipes |",
        "|---|---|",
        f"| agree (same reagents, same counts) | {diff['agree']} |",
        f"| disagree | {diff['disagree']} |",
        f"| client has no row | {diff['client_has_no_row']} |",
        f"| compared | {diff['compared']} |",
        "",
        f"Verdict: **{doc['verdict']}**.",
        "",
        "## Names and outputs",
        "",
        f"- reagent rows whose database `item_name` matches the client's item table:"
        f" {names['matched']}/{names['rows']}",
        f"- mismatched: {names['mismatched']}, unresolved by the client item table: {names['unresolved']}"
        + (f" (ids {names['known_misses']})" if names["known_misses"] else ""),
        "" if not names["unresolved"] else
        "  Those rows carry a NULL `item_name` in the database too: neither source names"
        " them, and the client's own table is the reason the label exists.",
        f"- crafted output agreed: {outputs.get('agree', 0)}/{outputs.get('compared', 0)}"
        + ("" if not outputs.get("skipped") else f" ({outputs['skipped']})"),
        "",
        f"## Wowhead-verified recipes (`verified_recipes.db`)",
        "",
        f"- {verified.get('recipes', 0)} recipes: {verified['agree']} agree,"
        f" {verified['disagree']} disagree, {verified['client_has_no_row']} with no client row",
        "",
        "## Client spells with reagents and no database recipe",
        "",
        f"{extras['spells']} spells.",
        "",
        "| why | spells |",
        "|---|---|",
    ]
    for reason, count in sorted(extras["reasons"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| {reason} | {count} |")
    if extras["by_profession"]:
        lines += ["", "By profession:", ""]
        for skill, count in extras["by_profession"].items():
            lines.append(f"- {skill}: {count}")
    for reason, sample in extras["samples"].items():
        named = [s["name"] or f"spell {s['spell_id']}" for s in sample[:4]]
        lines += ["", f"`{reason}` examples: " + ", ".join(named)]
    lines += [
        "",
        "`profession_no_created_item` is the recipe index's own filter: the database"
        " indexes crafts that make an item, so enchant-style scrolls and tinkers have"
        " no row by design. `unexpected` is the count that would matter -- a client"
        " craft that passes the builder's tests and is still missing -- and it is"
        f" **{len(extras['unexpected'])}**.",
        "",
    ]
    wago = doc["wago_mirror"]
    if wago.get("present"):
        lines += [
            "## The mirror the database is built from",
            "",
            f"`{wago['path']}`: {wago['spells']} spells,"
            f" {wago['only_in_mirror']} absent from the client export,"
            f" {wago['only_in_client']} only in the client,"
            f" {wago['differing']} differing on shared spells.",
            "",
            f"Of the mirror-only spells, {len(wago['only_in_mirror_that_are_recipes'])}"
            " are database recipes; of the client-only spells,"
            f" {len(wago['only_in_client_that_are_recipes'])}.",
            "",
        ]
    if diff["divergences"]:
        lines += ["## Divergent chains", ""]
        for row in diff["divergences"]:
            lines.append(f"### {row['name']} (spell {row['spell_id']}, {row['profession']})"
                         f" -- {row['kind']}")
            lines.append("")
            lines.append(f"- database: {_chain(row['db'])}")
            lines.append(f"- client:   {_chain(row['client'])}")
            lines.append("")
    return "\n".join(lines)


def _chain(pairs) -> str:
    if not pairs:
        return "(none)"
    return ", ".join(f"{p['name']} x{p['count']}" for p in pairs)


def summarise(doc: dict) -> str:
    diff, extras = doc["diff"], doc["client_only"]
    return (f"build {doc['build']}: {diff['agree']}/{diff['compared']} recipes agree,"
            f" {diff['disagree']} disagree, {diff['client_has_no_row']} client has no row;"
            f" {extras['spells']} client reagent spells without a recipe"
            f" ({extras['reasons']}); verdict {doc['verdict']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Diff the profession database's reagent chain against the client's SpellReagents.")
    ap.add_argument("--build", help="client build, full (1.60.1.71139) or as a dump records it (71139)")
    ap.add_argument("--tables-root", default=str(client_items.TABLES_ROOT),
                    help="client-tables directory (default: the polestar data sources)")
    ap.add_argument("--db", default=str(DB_DEFAULT), help="wow_forever.db to diff")
    ap.add_argument("--verified", default=str(VERIFIED_DEFAULT),
                    help="verified_recipes.db to diff as well")
    ap.add_argument("--export", action="store_true",
                    help="export SpellReagents and SkillLine into the build directory first")
    ap.add_argument("--forge", help="forge binary (else FORGE or PATH) for --export")
    ap.add_argument("--defs", help="WoWDBDefs checkout for forge (else WOWDBDEFS)")
    ap.add_argument("--wago", action="store_true",
                    help="also compare the wago mirror the database is built from")
    ap.add_argument("--document", action="store_true", help="one JSON object, the machine contract")
    ap.add_argument("--report", help="write the markdown report to this path")
    args = ap.parse_args(argv)

    try:
        if args.export:
            build_dir = client_items.find_build_dir(args.build, Path(args.tables_root))
            client_items.export_table("SpellReagents", build_dir, args.forge, args.defs)
            client_items.export_table("SkillLine", build_dir, args.forge, args.defs)
        doc = build_document(args)
    except client_items.ItemTableError as exc:
        if args.document:
            print(json.dumps({"ok": False, "refused": "client_table_unavailable",
                              "detail": str(exc)}, ensure_ascii=False))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    except (OSError, sqlite3.Error, ValueError) as exc:
        if args.document:
            print(json.dumps({"ok": False, "refused": "profession_db_unavailable",
                              "detail": f"{type(exc).__name__}: {exc}"}))
        else:
            print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.report:
        path = Path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(doc) + "\n", encoding="utf-8")
    if args.document:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
    else:
        print(summarise(doc))
        if args.report:
            print(f"report: {args.report}")
    return 0 if doc["verdict"] == "clean" else 1


if __name__ == "__main__":
    sys.exit(main())
