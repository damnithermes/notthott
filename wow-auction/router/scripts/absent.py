#!/usr/bin/env python3
"""The absence vocabulary: a document's null is never a zero.

A page that prints "0 recipes in scope", "0%" or "learn needed" has turned a
value this build never measured into a fact, and a number is more convincing
than a blank. So every numeric fact the auction documents quote as a
measurement obeys one rule:

  a watched field carries a value, or it carries `null` and a reason code in
  its own block's `nulls` map — never a default.

The codes are a closed set (`REASONS`) and each code owns one phrase. The site
holds the same three phrases in `wow-site/view.py`'s `ABSENT_TEXT` and renders
the phrase for the code it was handed; `testing/site_gates.py`'s
`absence-phrases` case goes red when the two tables disagree.

`watched()` is the contract: it names every field, its type, the block that says
where the measurement came from, and the code a missing source earns. `check()`
walks a document and returns every violation. `--self-test` builds each
schema's document from this module's own fixtures, proves it passes, then
removes each watched field in turn and proves the check names it — a check
blind to a field it claims to watch is decoration.

Usage:
  python3 absent.py --self-test        # the contract, against fixtures
  python3 absent.py --check PATH       # check one document on disk

Exit codes: 0 clean, 1 the document breaks the contract, 2 the self-test failed.
"""
import argparse
import json
import sys
from collections import namedtuple

# The closed set. `not_computed` is this document's own gap (a producer that
# never counted), `no_data` is the engine's input missing, `not_applicable` is
# a figure the request makes meaningless. Nothing else is legal: a fourth code
# is a decision, not a spelling.
REASONS = {
    "not_computed": "not computed for this document",
    "no_data": "not recorded in this build",
    "not_applicable": "not applicable to this request",
}

# Which schema is checked by which walker. A document from another producer is
# refused rather than passed: silence is how the old defaults survived.
SCHEMAS = (
    "wow-auction-plan/1",
    "wow-auction-report/1",
    "wow-auction-flips/1",
    "wow-auction-flip-scan/1",
    "wow-auction-vendor-watch/1",
)

Field = namedtuple("Field", "path block name kind source_present reason")
# kind: "count" | "number" | "bool" | "text"
# source_present: this build can measure it, so a null is a lie and a value is
#   the only honest answer; False means the source is missing and a value is
#   the lie. `reason` is the code a missing source must name, or None where the
#   value is always measured.


def reason(code):
    """The code, validated: the set is closed on purpose."""
    if code not in REASONS:
        raise ValueError(f"unknown absence reason {code!r}; the set is "
                         f"{sorted(REASONS)}")
    return code


def null(block, name, code):
    """Leave `name` null on `block`, and record why beside it."""
    block[name] = None
    block.setdefault("nulls", {})[name] = reason(code)
    return block


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool)


def watched(document):
    """Every watched field of `document`, as `Field` rows.

    This is the contract table in code: add a field here and the check, the
    blind-spot sweep and the site's case all learn about it at once.
    """
    schema = document.get("schema")
    if schema in ("wow-auction-plan/1", "wow-auction-report/1"):
        index = document.get("recipe_index")
        if isinstance(index, dict):
            for name in ("scoped_recipes", "unknown_recipes"):
                yield Field("recipe_index", index, name, "count", True, None)
        totals = document.get("totals")
        if isinstance(totals, dict):
            spent = totals.get("spent_copper")
            spent_now = _count(spent) and spent > 0
            for name in ("roi", "profit_per_gold"):
                yield Field("totals", totals, name, "number", spent_now,
                            "not_applicable")
    elif schema == "wow-auction-flips/1":
        known_source = document.get("known_source")
        if isinstance(known_source, dict):
            recorded = known_source.get("known_state") == "recorded"
            yield Field("known_source", known_source, "known_recipes",
                        "count", recorded, "no_data")
        else:
            recorded = False
        for position, row in enumerate(document.get("rows") or []):
            if not isinstance(row, dict):
                continue
            path = f"rows[{position}]"
            yield Field(path, row, "known", "bool", recorded, "no_data")
            # A cap needs a reagent list to be a cap, and a cost to divide the
            # purse by; with neither, "0 crafts" is a limit this build invented.
            yield Field(path, row, "depth_crafts", "count",
                        bool(row.get("reagents")), "not_applicable")
            yield Field(path, row, "max_crafts", "count",
                        bool(row.get("cost")), "not_applicable")
        for name, block in sorted((document.get("stats") or {}).items()):
            if not isinstance(block, dict):
                continue
            for key in ("known", "unknown"):
                yield Field(f"stats[{name}]", block, key, "count",
                            recorded, "no_data")
    elif schema == "wow-auction-flip-scan/1":
        floor = document.get("floor")
        if isinstance(floor, dict):
            for name in ("min_listings", "max_ratio", "min_net_copper"):
                yield Field("floor", floor, name, "number", True, None)
    elif schema == "wow-auction-vendor-watch/1":
        limits = document.get("limits")
        if isinstance(limits, dict):
            for name in ("min_net", "min_ratio", "max_age_minutes"):
                yield Field("limits", limits, name, "number", True, None)


def _structure(document):
    """The blocks the walkers need; a missing one is a shape failure, not a null."""
    problems = []
    schema = document.get("schema")
    if schema not in SCHEMAS:
        return [f"schema {schema!r} has no absence contract; expected one of "
                f"{', '.join(SCHEMAS)}"]
    if schema in ("wow-auction-plan/1", "wow-auction-report/1"):
        for key in ("recipe_index", "totals"):
            if not isinstance(document.get(key), dict):
                problems.append(f"{key} is missing: the plan counts its own "
                                f"index and totals")
    elif schema == "wow-auction-flips/1":
        known_source = document.get("known_source")
        if not isinstance(known_source, dict):
            problems.append("known_source is missing: the known counts have no "
                            "provenance block")
        elif known_source.get("known_state") not in ("recorded", "absent"):
            problems.append("known_source.known_state is missing: the document "
                            "does not say whether it read the known recipes")
    elif schema == "wow-auction-flip-scan/1":
        if not isinstance(document.get("floor"), dict):
            problems.append("floor is missing: a scan without its floor is not "
                            "a scan")
    elif schema == "wow-auction-vendor-watch/1":
        if not isinstance(document.get("limits"), dict):
            problems.append("limits is missing: a watch without its floor is "
                            "not a watch")
    return problems


def _validate(field, problems):
    where = f"{field.path}.{field.name}"
    nulls = field.block.get("nulls") or {}
    if field.name not in field.block:
        problems.append(f"{where} is absent: a watched field is null with a "
                        f"reason, never missing")
        return
    value = field.block[field.name]
    code = nulls.get(field.name)
    if code is not None and code not in REASONS:
        problems.append(f"{where} names {code!r}, which is not one of "
                        f"{sorted(REASONS)}")
        return
    if value is None:
        if field.source_present:
            problems.append(f"{where} is null although this build measured it")
        elif code is None:
            problems.append(f"{where} is null without a reason code")
        elif field.reason and code != field.reason:
            problems.append(f"{where} names {code!r}; the source it lacks is "
                            f"{field.reason!r}")
        return
    if code is not None:
        problems.append(f"{where} carries the reason {code!r} for a value it "
                        f"has")
    if not field.source_present:
        problems.append(f"{where} is {value!r} while the source it measures is "
                        f"absent")
        return
    expected = {"count": _count,
                "number": lambda item: (isinstance(item, (int, float))
                                        and not isinstance(item, bool)),
                "bool": lambda item: isinstance(item, bool),
                "text": lambda item: isinstance(item, str)}[field.kind]
    if not expected(value):
        problems.append(f"{where} is {value!r}, not a {field.kind}")


def check(document):
    """Every violation of the contract in `document`; empty means clean."""
    problems = _structure(document)
    for field in watched(document):
        _validate(field, problems)
    return problems


def _locate(document, path):
    """The block a `Field.path` names in `document` (`rows[2]`, `stats[Alchemy]`)."""
    head, _, rest = path.partition("[")
    block = document.get(head)
    if rest and block is not None:
        key = rest.rstrip("]")
        block = block[int(key)] if isinstance(block, list) else block.get(key)
    return block


# --------------------------------------------------------------------- gate
def _fixtures(tmp):
    """The five documents this module's own producers emit, from committed data."""
    import ah_contract
    import ah_settings
    import all_recipe_flips
    import auction_plan
    import auction_report
    import wow_blizzard_flip_scan
    import wow_vendor_watch

    known_path = (ah_settings.ROOT / "testing/fixtures/auction-report/"
                  "known-recipes.json")
    known = json.loads(known_path.read_text(encoding="utf-8"))
    kb = auction_report.build_kb(known, tmp / "known-recipes.db")
    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                              cli={"player.professions": ["Alchemy"]}, env={})
    moment = ah_contract.parse_now("2026-12-03T00:10:00Z")
    built = []

    def snapshot(payload_editor=None):
        doc = ah_contract.load_fixture()
        if payload_editor is not None:
            payload_editor(doc["players"]["canary-player"]["payload"])
        doc["listings"] += [
            [1, 100, 1, "c"], [1, 120, 9, "c"],
            [2, 500, 5, "h"],
            [3, 4000, 10, "h"],
            [4, 900, 5, "h"],
        ]
        cache = ah_contract.build_fixture(doc, tmp / f"cache-{len(built) + 1}.db")
        built.append(cache)
        return ah_contract.read(cfg, db_path=cache, now=moment, with_offers=True)

    def drop_known(payload):
        for group in payload["primaries"] + payload["secondaries"]:
            for tier in group.get("tiers") or []:
                tier.pop("known_recipes", None)

    snap = snapshot()
    plan = dict(auction_plan.plan(cfg, snap, kb_path=kb), ok=True,
                schema=auction_plan.PLAN_SCHEMA)
    flips, _rows = all_recipe_flips.screen(cfg, snap, kb_path=kb)
    flips = dict(flips, ok=True, schema=all_recipe_flips.FLIPS_SCHEMA)
    scan_rows, scan_names, scan_snap = wow_blizzard_flip_scan.scan(
        cfg, db_path=snap["cache"]["path"], now=moment, with_names=False)
    scan = wow_blizzard_flip_scan.document(scan_rows, scan_names, scan_snap)
    vendor_path = tmp / "vendor-prices.json"
    vendor_path.write_text(json.dumps({
        "schema": "wow-auction-vendor-prices/1", "source": "absent canary",
        "observed_at": "2026-12-03T00:00:00Z", "items": {"5": 30}}),
        encoding="utf-8", newline="")
    vendor = wow_vendor_watch.build_document(
        cfg, snap, vendor_path, wow_vendor_watch.MIN_NET,
        wow_vendor_watch.MIN_RATIO, now=snap["freshness"]["now"], kb=kb)
    blank_snap = snapshot(drop_known)
    blank_flips, _rows = all_recipe_flips.screen(cfg, blank_snap, kb_path=kb)
    blank_flips = dict(blank_flips, ok=True,
                       schema=all_recipe_flips.FLIPS_SCHEMA)
    return {"plan": plan, "flips": flips, "scan": scan, "vendor": vendor,
            "no-known": blank_flips}, cfg, blank_snap


def self_test():
    """Prove the check passes real documents and catches every planted absence."""
    import tempfile
    from pathlib import Path

    failures = []

    def ok(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(label)
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    def names(problems, where):
        return any(problem.startswith(where) for problem in problems)

    with tempfile.TemporaryDirectory() as tmp:
        documents, cfg, blank_snap = _fixtures(Path(tmp))

        for label, document in documents.items():
            problems = check(document)
            ok(f"the {label} document passes the contract", problems == [],
               "; ".join(problems[:3]))

        # Absence with a reason is the honest path, not a violation: the
        # forgetful cache carries no known_recipe entries at all.
        blank = documents["no-known"]
        ok("a cache without a known list records the absence, not zero",
           blank["known_source"].get("known_state") == "absent"
           and blank["known_source"].get("known_recipes") is None
           and blank["rows"][0].get("known") is None
           and (blank["rows"][0].get("nulls") or {}).get("known") == "no_data",
           json.dumps(blank["rows"][0].get("nulls")))
        try:
            import auction_plan
            auction_plan.plan(
                cfg, blank_snap,
                kb_path=Path(tmp) / "known-recipes.db")
            refused = None
        except Exception as exc:  # noqa: BLE001 - the code is the assertion
            refused = getattr(exc, "code", None)
        ok("a plan without the known list refuses by name",
           refused == "known_recipes_not_recorded", str(refused))

        # Every watched field, one at a time: remove it, null it without a
        # reason, null it under a code outside the set, or give it a value its
        # source cannot support. A check blind to one field fails here.
        for label, document in documents.items():
            for field in list(watched(document)):
                where = f"{field.path}.{field.name}"
                probe = json.loads(json.dumps(document))
                block = _locate(probe, field.path)
                block.pop(field.name, None)
                ok(f"{label}: a missing {where} is named",
                   names(check(probe), where), where)
                probe = json.loads(json.dumps(document))
                block = _locate(probe, field.path)
                block[field.name] = None
                (block.get("nulls") or {}).pop(field.name, None)
                ok(f"{label}: a null {where} without a reason is named",
                   names(check(probe), where), where)
                probe = json.loads(json.dumps(document))
                block = _locate(probe, field.path)
                block.setdefault("nulls", {})[field.name] = "missing"
                ok(f"{label}: a {where} code outside the set is named",
                   names(check(probe), where), where)
                if field.source_present:
                    probe = json.loads(json.dumps(document))
                    block = _locate(probe, field.path)
                    block[field.name] = None
                    block.setdefault("nulls", {})[field.name] = (
                        field.reason or "no_data")
                    ok(f"{label}: a null {where} this build measured is named",
                       names(check(probe), where), where)
                else:
                    # The planted builder bug: a plausible zero for a figure
                    # whose source was never read.
                    probe = json.loads(json.dumps(document))
                    block = _locate(probe, field.path)
                    block[field.name] = 0 if field.kind != "bool" else False
                    (block.get("nulls") or {}).pop(field.name, None)
                    ok(f"{label}: a plausible {where} with no source is named",
                       names(check(probe), where), where)

        # A reason on a field that holds a value is the other half of the lie.
        document = json.loads(json.dumps(documents["flips"]))
        reason_map = document["rows"][0].setdefault("nulls", {})
        reason_map["known"] = "no_data"
        ok("a measured known flag carrying a reason is named",
           names(check(document), "rows[0].known"))

        ok("the reason set is closed",
           sorted(REASONS) == ["no_data", "not_applicable", "not_computed"],
           str(sorted(REASONS)))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(__doc__ or "absent").splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--self-test", action="store_true",
                        help="prove the contract against fixtures and plants")
    parser.add_argument("--check", metavar="PATH",
                        help="check one document on disk (exit 1 on a violation)")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.check:
        parser.print_help()
        return 2
    with open(args.check, encoding="utf-8") as handle:
        document = json.load(handle)
    problems = check(document)
    if problems:
        for problem in problems:
            print(f"VIOLATION {problem}")
        return 1
    print("clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
