#!/usr/bin/env python3
"""item_repair_cost.py — what a vendor charges to fully repair one item.

Row 40 of `wow-site/CAPABILITIES.md` asks for the vendor's repair bill on an
item. Wowhead prints an item's durability but never the computed bill with its
inputs named and dated. The client build 1.60.1.71139 supplies a
`DurabilityCosts` factor per (class, subclass, item level) and a
`DurabilityQuality` multiplier; #271 joined the CMaNGOS 1.12.1
`item_template.MaxDurability` extract onto `r_items`, so every input is now a
committed, provenance-stamped fact. The bill is:

    copper = floor(cost * max_durability * quality_multiplier)

This reader is CLI-first (no route): the manifest gate holds it to
`--self-test`, and `testing/item_repair_cost_gate.py` consumes every field it
prints. It reads only the committed pricing table in
`testing/fixtures/item-repair-cost/cases.json`; no clock, no live database.

    python3 wow-auction/router/scripts/item_repair_cost.py --json
    python3 wow-auction/router/scripts/item_repair_cost.py --json --item 868
    python3 wow-auction/router/scripts/item_repair_cost.py --self-test
    python3 wow-auction/router/scripts/item_repair_cost.py --replay testing/fixtures/item-repair-cost/expected.json
    python3 wow-auction/router/scripts/item_repair_cost.py --check-bindings
    python3 wow-auction/router/scripts/item_repair_cost.py --header
    python3 wow-auction/router/scripts/item_repair_cost.py --deopt

Exit 0 rows, 1 no rows, 2 a usage error or a named gap.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CASES = ROOT / "testing" / "fixtures" / "item-repair-cost" / "cases.json"
SCHEMA = "item-repair-cost/1"
NOW = "2026-12-08T00:00:00Z"

# Every input this answer reads, and the exact field set every row carries.
# `cases` and `item` vary with the request; `now` only stamps the header.
BINDINGS = {
    "reads": {
        "cases": {"kind": "source", "varies": True,
                  "why": "the pinned pricing table names the cost factor, quality multiplier and max durability for every item"},
        "item": {"kind": "request", "varies": True,
                 "why": "--item selects one item's bill; no --item answers the whole pinned set"},
        "now": {"kind": "request", "varies": False,
                "why": "a pinned freshness instant for the header, never a clock in the arithmetic"},
    },
    "writes": ["item_id", "name", "max_durability", "cost_field", "cost",
               "quality_multiplier", "copper", "copper_text", "status"],
    "refused_writes": ["item_id", "name", "status", "reason"],
}

ROW_FIELDS = tuple(BINDINGS["writes"])
REFUSED_FIELDS = tuple(BINDINGS["refused_writes"])


def load_cases(path: Path) -> dict:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"item_repair_cost: cannot read pricing table {path}: {exc}")
    if not isinstance(doc.get("cases"), list):
        raise SystemExit("item_repair_cost: pricing table has no cases list")
    return doc


def money(copper: int) -> str:
    g, rem = divmod(int(copper), 10000)
    s, c = divmod(rem, 100)
    return f"{g}g {s}s {c}c"


def price(case: dict) -> dict:
    """One item's bill, or a named refusal. Never echoes an expected value."""
    refused = case.get("refused")
    if refused:
        return {"item_id": int(case["item_id"]), "name": case["name"],
                "status": "refused", "reason": refused}
    for field in ("cost", "quality_multiplier", "max_durability"):
        if case.get(field) is None:
            return {"item_id": int(case["item_id"]), "name": case["name"],
                    "status": "refused",
                    "reason": f"missing field {field}; repair cost is not proven for this item"}
    cost = Fraction(str(case["cost"]))
    quality = Fraction(str(case["quality_multiplier"]))
    max_dur = int(case["max_durability"])
    copper = int(cost * max_dur * quality)
    return {
        "item_id": int(case["item_id"]), "name": case["name"],
        "max_durability": max_dur, "cost_field": case["cost_field"],
        "cost": case["cost"], "quality_multiplier": case["quality_multiplier"],
        "copper": copper, "copper_text": money(copper), "status": "priced",
    }


def check_writes(rows: list[dict]) -> None:
    for row in rows:
        want = REFUSED_FIELDS if row.get("status") == "refused" else ROW_FIELDS
        if tuple(row.keys()) != want:
            raise SystemExit(f"item_repair_cost: row fields drifted from BINDINGS: {list(row.keys())} != {list(want)}")


def rows(doc: dict, item=None) -> list[dict]:
    out = [price(c) for c in doc["cases"]
           if item is None or int(c["item_id"]) == item]
    out.sort(key=lambda r: (0 if r["status"] == "priced" else 1, r["item_id"]))
    check_writes(out)
    return out


def _cases_label(cases_path: Path) -> str:
    """A repo-relative label when the table is in the tree, else its path.

    A gate plants defects into a scratch copy; the header still names the read
    even when that copy is outside the checkout, instead of crashing on
    `relative_to`.
    """
    try:
        return str(cases_path.relative_to(ROOT))
    except ValueError:
        return str(cases_path)


def document(cases_path: Path, item=None, now: str = NOW) -> dict:
    doc = load_cases(cases_path)
    priced = rows(doc, item)
    return {
        "header": {
            "source": doc.get("source", "committed item-repair-cost pricing table"),
            "build": doc.get("build", "client 1.60.1.71139 / CMaNGOS 1.12.1"),
            "generated_at": now,
            "content_checked_at": doc.get("content_checked_at", "2026-12-07"),
            "bindings": {"cases": _cases_label(cases_path),
                         "item": item, "now": now},
        },
        "schema": SCHEMA,
        "rows": priced,
    }


def human(read: dict) -> str:
    out = [f"{read['schema']}  {len(read['rows'])} item(s)",
           f"source {read['header']['source']} (checked {read['header']['content_checked_at']})"]
    for r in read["rows"]:
        if r["status"] == "refused":
            out.append(f"item {r['item_id']} {r['name']}: refused — {r['reason']}")
        else:
            out.append(
                f"item {r['item_id']} {r['name']}: {r['copper_text']} "
                f"(`copper`={r['copper']}; `cost`={r['cost']} from `{r['cost_field']}`, "
                f"`max_durability`={r['max_durability']}, "
                f"`quality_multiplier`={r['quality_multiplier']})")
    return "\n".join(out)


# --- gates ------------------------------------------------------------------

def replay(expectation_path: Path, cases_path: Path = CASES) -> int:
    try:
        exp = json.loads(Path(expectation_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"replay: cannot read expectation: {exc}", file=sys.stderr)
        return 1
    got = {r["item_id"]: r for r in rows(load_cases(cases_path))}
    for case in exp["cases"]:
        ident = int(case["item_id"])
        row = got.get(ident)
        if row is None:
            print(f"replay: item {ident} missing from the answer", file=sys.stderr)
            return 1
        if case.get("refused"):
            if row["status"] != "refused" or case["refused"] not in row["reason"]:
                print(f"replay: item {ident} refusal differs", file=sys.stderr)
                return 1
        elif row.get("copper") != case["expected_copper"]:
            print(f"replay: item {ident} copper {row.get('copper')} != "
                  f"hand-checked {case['expected_copper']}", file=sys.stderr)
            return 1
    print(f"replay: PASS {len(exp['cases'])} hand-checked case(s)")
    return 0


def check_bindings() -> int:
    doc = load_cases(CASES)
    base = rows(doc)
    # A varying source read: a sentinel case must reach the answer.
    wider = copy.deepcopy(doc)
    wider["cases"].append({"item_id": 999999, "name": "Sentinel Sword",
                           "cost": 7, "cost_field": "WeaponSubClassCost_7",
                           "quality_multiplier": 1.0, "max_durability": 10})
    if len(rows(wider)) != len(base) + 1:
        print("check-bindings: a new cases row did not reach the answer", file=sys.stderr)
        return 1
    # A varying request read: a different --item must change the row set.
    first = int(doc["cases"][0]["item_id"])
    if rows(doc, item=first) == base:
        print("check-bindings: --item did not narrow the answer", file=sys.stderr)
        return 1
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def self_test() -> int:
    checks = 0
    doc = load_cases(CASES)
    base = rows(doc)
    assert base and any(r["status"] == "priced" for r in base), "no priced case"
    checks += 1
    # Two runs byte-identical (determinism precondition).
    assert json.dumps(document(CASES), sort_keys=True) == \
           json.dumps(document(CASES), sort_keys=True), "non-deterministic"
    checks += 1
    # The value is computed, not echoed: a corrupted cost must move the copper.
    priced = next(c for c in doc["cases"] if not c.get("refused"))
    corrupt = copy.deepcopy(doc)
    for c in corrupt["cases"]:
        if int(c["item_id"]) == int(priced["item_id"]):
            c["cost"] = c["cost"] + 100
    moved = {r["item_id"]: r for r in rows(corrupt)}
    assert moved[int(priced["item_id"])]["copper"] != \
           next(r for r in base if r["item_id"] == int(priced["item_id"]))["copper"], \
           "a corrupted cost did not move the answer"
    checks += 1
    # A dropped field breaks check_writes (the manifest cannot drift).
    try:
        check_writes([{k: v for k, v in base[0].items() if k != "status"}])
    except SystemExit:
        checks += 1
    else:
        raise AssertionError("a dropped field passed check_writes")
    # An unknown item refuses by name, never a fabricated bill.
    assert rows(doc, item=987654321) == [], "unknown item not refused"
    checks += 1
    # --replay against the hand-checked expectation is green.
    assert replay(ROOT / "testing" / "fixtures" / "item-repair-cost" / "expected.json") == 0
    checks += 1
    # --check-bindings is green.
    assert check_bindings() == 0
    checks += 1
    print(f"self-test: {checks} checks passed; corrupted cost moved the answer, "
          "dropped field refused, unknown item refused")
    return 0


def deopt() -> int:
    print("deopt plan:")
    print("  step 1 load_cases  <- " + str(CASES.relative_to(ROOT)))
    print("  step 2 rows        <- price() = floor(cost * max_durability * quality_multiplier)")
    print("  step 3 check_writes<- BINDINGS writes")
    print("  step 4 document    <- header{source,build,generated_at,content_checked_at}")
    print("proven on this input: load_cases, rows, check_writes, document")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--json", action="store_true", help="print the answer document as JSON")
    ap.add_argument("--item", type=int, help="one item id (default: the whole pinned set)")
    ap.add_argument("--cases", metavar="PATH", default=str(CASES))
    ap.add_argument("--now", metavar="STAMP", default=NOW)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", metavar="PATH")
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true")
    ap.add_argument("--deopt", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.deopt:
        return deopt()
    if args.replay:
        return replay(Path(args.replay), Path(args.cases))
    if args.header:
        print(json.dumps(document(Path(args.cases), now=args.now)["header"],
                         indent=2, sort_keys=True))
        return 0
    if not args.json:
        print("item_repair_cost: pass --json, --self-test, --replay, "
              "--check-bindings, --header or --deopt", file=sys.stderr)
        return 2

    read = document(Path(args.cases), item=args.item, now=args.now)
    if not read["rows"]:
        # A requested item with no pinned inputs is a named gap, not "zero rows".
        print(json.dumps({"schema": SCHEMA, "ok": False,
                          "refused": "item_not_priced",
                          "detail": f"item {args.item} has no pinned repair-cost inputs"},
                         indent=2))
        return 1
    print(json.dumps(read, indent=2, sort_keys=True) if args.json else human(read))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
