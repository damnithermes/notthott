#!/usr/bin/env python3
"""Auction module stress suite: replay a pinned snapshot, prove the report's
invariants, walk the refusal matrix, and keep the module player-parametric.

`auction_plan.py --self-test` and `auction_report.py --self-test` test their own
fixtures in-process. This suite is the one that runs the *real* CLI the way cron
and a frontend do: a pinned cache and a pinned recipe index, a pinned `--now`, a
subprocess exit code per refusal, and a document checked against invariants
written here rather than borrowed from the module under test. It is also the
gate that would have caught the `recipe_reagents.name` crash: that input is a
committed negative control and must refuse by name, not raise a traceback.

Three negative controls keep the suite honest:
  * the identity literals the settings layer removed (`douglas-falcon`,
    `house 111`, `ruleset 2`) planted in a copy of a real module must be found;
  * the old `recipe_reagents.name` KB shape must refuse `refused_schema`;
  * the report's invariant gate removed from a copy must let a double-spent
    plan through, and this suite's own invariants must still catch it.

Run:  python3 testing/auction_stress.py [--keep]
Exit 0 clean, 1 any check failed, 2 usage.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "wow-auction/router/scripts"
MODULE_ROOT = ROOT / "wow-auction/router"
REPORT_SCRIPT = SCRIPTS / "auction_report.py"
CONTRACT_SCRIPT = SCRIPTS / "ah_contract.py"
FIXTURES = ROOT / "testing/fixtures/auction-report"
CANARY_SETTINGS = ROOT / "testing/fixtures/auction-settings/settings-canary.json"
RECIPE_DOC = MODULE_ROOT / "recipe/auction-player-report.md"
CHANGELOG = ROOT / "CHANGELOG.md"
NOW = "2026-12-03T00:10:00Z"
TIMEOUT = 180

sys.path.insert(0, str(SCRIPTS))

import ah_contract  # noqa: E402

# Vendor facts need a client table; a checkout does not carry one
# (ATTRIBUTION.md). Point the contract at the committed fixture build so
# the stress proves the same property on any machine.
FIXTURE_CLIENT_TABLES = ROOT / "testing/fixtures/client-build/read"
ah_contract.CLIENT_TABLES = FIXTURE_CLIENT_TABLES
# the report runs ah_contract as a subprocess, so the fixture goes by env too
os.environ["NOTTHOTT_CLIENT_TABLES"] = str(FIXTURE_CLIENT_TABLES)
ah_contract.reset_vendor_cache()

import ah_settings  # noqa: E402
import auction_plan  # noqa: E402
import auction_report  # noqa: E402

REPORT_SCHEMA = auction_report.REPORT_SCHEMA
REQUIRED_KEYS = auction_report.REQUIRED_KEYS

# The identity literals the settings layer removed. Regex, because the old code
# wrote `HOUSE = 111` and `RULESET = 2` as well as prose. Built from fragments so
# this file stays clean if the scan is ever pointed at the whole testing tree.
HARDCODE_PATTERNS = (
    ("character-literal", re.compile("douglas" + r"[-_ ]" + "falcon", re.IGNORECASE)),
    ("house-literal", re.compile(r"(?:house\s*[=:]\s*\d+|house\s+111(?!\d))",
                                 re.IGNORECASE)),
    ("ruleset-literal", re.compile(r"(?:ruleset\s*[=:]\s*\d+|ruleset\s+2(?!\d))",
                                   re.IGNORECASE)),
)


# ------------------------------------------------------------------ source
def module_files(root=None):
    root = Path(root or MODULE_ROOT)
    return sorted(path for path in root.rglob("*.py")
                  if "__pycache__" not in path.parts)


def scan_source(text, label="<source>"):
    """Findings for the identity literals that must never be in module code."""
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        for rule, pattern in HARDCODE_PATTERNS:
            if pattern.search(line):
                findings.append({"file": label, "line": number, "rule": rule,
                                 "detail": line.strip()})
    return findings


def scan_paths(paths):
    findings = []
    for path in paths:
        findings.extend(scan_source(Path(path).read_text(encoding="utf-8"), str(path)))
    return findings


# -------------------------------------------------------------- invariants
def copper_leaks(value, path="", leaks=None):
    leaks = [] if leaks is None else leaks
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}" if path else str(key)
            if str(key).endswith("_copper") and not (
                    isinstance(item, int) and not isinstance(item, bool)):
                leaks.append(f"{where}={item!r}")
            copper_leaks(item, where, leaks)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            copper_leaks(item, f"{path}[{index}]", leaks)
    return leaks


def vendor_price_leaks(value, path="", leaks=None):
    """Every vendor block quoting a 0g price. The table's 0 means 'no price'.

    A vendor block may be absent (an id the client cannot answer) and may carry
    a quality with no price (not vendorable); what it may never do is turn the
    table's 0 into a rendered 0g quote.
    """
    leaks = [] if leaks is None else leaks
    if isinstance(value, dict):
        vendor = value.get("vendor")
        if isinstance(vendor, dict):
            where = f"{path}.vendor" if path else "vendor"
            for key in ("sell_copper", "buy_copper"):
                if key in vendor and not (
                        isinstance(vendor[key], int)
                        and not isinstance(vendor[key], bool)
                        and vendor[key] > 0):
                    leaks.append(f"{where}.{key}={vendor[key]!r}")
        for key, item in value.items():
            vendor_price_leaks(item, f"{path}.{key}" if path else str(key), leaks)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            vendor_price_leaks(item, f"{path}[{index}]", leaks)
    return leaks


def report_invariants(doc):
    """Invariants written independently of the module under test."""
    problems = []
    missing = [key for key in REQUIRED_KEYS if key not in doc]
    if missing:
        return ["missing keys: " + ", ".join(missing)]
    if doc["ok"] is not True or doc["schema"] != REPORT_SCHEMA:
        problems.append("not an ok wow-auction-report/1 document")
    if doc["player"]["character"] != doc["scope"]["player"]["character"]:
        problems.append("player block names another character than the scope")
    if not doc["player"]["professions"]:
        problems.append("player block has no professions")

    budget, totals = doc["budget"], doc["totals"]
    if totals["spent_copper"] > budget["copper"]:
        problems.append("spend exceeds the purse")
    if budget["left_copper"] != budget["copper"] - totals["spent_copper"]:
        problems.append("purse left does not equal copper minus spend")
    if totals["profit_copper"] != totals["revenue_copper"] - totals["spent_copper"]:
        problems.append("profit does not equal revenue minus spend")
    if totals["crafts"] != sum(line["crafts"] for line in doc["crafts"]):
        problems.append("craft counts do not add up")
    if totals["spent_copper"] != sum(line["spent_copper"] for line in doc["crafts"]):
        problems.append("craft spend does not add up")
    if totals["revenue_copper"] != sum(line["revenue_copper"] for line in doc["crafts"]):
        problems.append("craft revenue does not add up")
    if (doc["headline"]["verdict"] == "craft") != bool(doc["crafts"]):
        problems.append("headline verdict disagrees with the craft list")

    cut = doc["scope"]["cut"]
    for line in doc["crafts"]:
        if line["units"] != line["crafts"] * line["output_count"]:
            problems.append(f"{line['recipe']}: units do not match crafts")
        if line["profit_copper"] != line["revenue_copper"] - line["spent_copper"]:
            problems.append(f"{line['recipe']}: profit line does not add up")
        if sum(reagent["copper"] for reagent in line["reagents"]) != line["spent_copper"]:
            problems.append(f"{line['recipe']}: reagent costs do not sum to the line")
        if line["sale_unit_after_cut"] <= 0:
            problems.append(f"{line['recipe']}: sale unit is not positive")

    for key, block in doc["sales"].items():
        if block["planned_units"] > block["fast_units"]:
            problems.append(f"{block['name']}: planned past the fast band")
        if key not in doc["liquidity"]:
            problems.append(f"sales[{key}] has no liquidity block")

    for key, block in doc["liquidity"].items():
        units = int(block["units"])
        if not units:
            problems.append(f"liquidity[{key}] has no units")
            continue
        if block["fast_units"] != max(1, -(-units * 15 // 100)):
            problems.append(f"{block['name']}: fast band does not match the book")
        if block["sale_unit_after_cut"] != int(block["market_unit"] * (1 - cut)):
            problems.append(f"{block['name']}: sale price is not the market after the cut")
        if not block["market_unit"] <= block["max_unit"]:
            problems.append(f"{block['name']}: market price exceeds the book's maximum")
        curve = block["curve"]
        if not curve:
            problems.append(f"{block['name']}: floor has no curve")
            continue
        if int(curve[0]["unit_price"]) != int(block["floor_unit"]):
            problems.append(f"{block['name']}: curve does not start at the floor")
        prices = [int(level["unit_price"]) for level in curve]
        depths = [int(level["units_at_or_below"]) for level in curve]
        if prices != sorted(set(prices)):
            problems.append(f"{block['name']}: curve prices are not strictly ascending")
        if depths != sorted(depths):
            problems.append(f"{block['name']}: curve depth runs backwards")
        if depths[-1] > units:
            problems.append(f"{block['name']}: curve counts more units than the book")

    leaks = copper_leaks(doc)
    if leaks:
        problems.append("non-integer copper: " + ", ".join(leaks[:3]))
    return problems


# ----------------------------------------------------------------- fixtures
def build_fixtures(tmp):
    """Materialise the pinned snapshot, the thin one, the KB and the broken KB."""
    fixtures = {}

    def document(name):
        return auction_report.load_fixture(FIXTURES / name)

    fixtures["cache"] = ah_contract.build_fixture(
        document("snapshot-canary.json"), tmp / "snapshot-canary.db")
    fixtures["thin"] = ah_contract.build_fixture(
        document("snapshot-thin-sales.json"), tmp / "snapshot-thin-sales.db")
    fixtures["kb"] = auction_report.build_kb(
        document("known-recipes.json"), tmp / "known-recipes.db")
    fixtures["drifted"] = auction_report.build_kb(
        document("known-recipes.json"), tmp / "drifted.db", reagent_name_column="name")
    stranger = document("snapshot-canary.json")
    stranger["players"] = {}
    fixtures["no_player"] = ah_contract.build_fixture(
        stranger, tmp / "no-player.db")

    # A market holding three REAL item ids, so the client's ItemSparse answers
    # for all of them: 2589 Linen Cloth is a vendorable trade good, 2944 Cursed
    # Eye of Paleth is quality 2 with a vendor price of 0 in both directions,
    # 258882 Worn Greatsword is quality 1 that a vendor buys and sells. Three
    # rows, so a vendor column that only fills its first row cannot hide.
    vendor_doc = document("snapshot-canary.json")
    vendor_doc["listings"] = list(vendor_doc["listings"]) + [
        [2589, 400, 20, "c"],     # Linen Cloth: 20 units at 4s each
        [2944, 9000, 10, "h"],    # Cursed Eye: 10 units at 90s each
        [258882, 5000, 10, "h"],  # Worn Greatsword: 10 units at 50s each
    ]
    payload = vendor_doc["players"]["canary-player"]["payload"]
    alchemy = next(group for group in payload["primaries"]
                   if group["profession"]["name"] == "Alchemy")
    alchemy["tiers"][0]["known_recipes"].append(
        {"id": 9001, "name": "Vendor Canary"})
    alchemy["tiers"][0]["known_recipes"].append(
        {"id": 9002, "name": "Second Vendor Canary"})
    fixtures["vendor_cache"] = ah_contract.build_fixture(
        vendor_doc, tmp / "vendor.db")
    kb_doc = document("known-recipes.json")
    kb_doc["items"] = list(kb_doc["items"]) + [[2589, "Linen Cloth"],
                                               [2944, "Cursed Eye of Paleth"],
                                               [258882, "Worn Greatsword"]]
    kb_doc["recipes"] = list(kb_doc["recipes"]) + [{
        "spell_id": 9001, "name": "Vendor Canary", "profession": "Alchemy",
        "output_item_id": 2944, "output_item_name": "Cursed Eye of Paleth",
        "output_count": 1, "cooldown_ms": 0, "skill_tier": 0,
        "required_skill": 1, "reagents": [[2589, "Linen Cloth", 2]],
    }, {
        "spell_id": 9002, "name": "Second Vendor Canary", "profession": "Alchemy",
        "output_item_id": 258882, "output_item_name": "Worn Greatsword",
        "output_count": 1, "cooldown_ms": 0, "skill_tier": 0,
        "required_skill": 1, "reagents": [[2589, "Linen Cloth", 1]],
    }]
    fixtures["vendor_kb"] = auction_report.build_kb(kb_doc, tmp / "vendor-kb.db")
    return fixtures


def run_report(args, timeout=TIMEOUT):
    """Run the real CLI with every ambient auction override stripped."""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("WOW_AUCTION_", "WOW_API_"))}
    command = [sys.executable, str(REPORT_SCRIPT),
               "--settings", str(CANARY_SETTINGS), "--now", NOW,
               "--json", *args]
    return subprocess.run(command, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          env=env, timeout=timeout)


def run_contract(args, timeout=TIMEOUT):
    """Run the read model's CLI, which is the item row a caller gets."""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("WOW_AUCTION_", "WOW_API_"))}
    command = [sys.executable, str(CONTRACT_SCRIPT),
               "--settings", str(CANARY_SETTINGS), "--now", NOW, *args]
    return subprocess.run(command, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          env=env, timeout=timeout)


def refusal_cases(tmp, fixtures):
    """(label, extra CLI args, expected refusal code) for every input class."""
    cache, kb = str(fixtures["cache"]), str(fixtures["kb"])
    base = ["--db", cache, "--kb", kb]
    return [
        ("a cache that was never written", ["--db", str(tmp / "never.db"),
                                            "--kb", kb], "missing_snapshot"),
        ("a realm the cache was not written for",
         base + ["--realm", "Elsewhere"], "unknown_realm"),
        ("another market", base + ["--house", "111"], "market_mismatch"),
        ("a stale snapshot", base + ["--max-age-minutes", "1"], "stale_snapshot"),
        ("a cache without this player's row",
         ["--db", str(fixtures["no_player"]), "--kb", kb], "no_player_snapshot"),
        ("an old recipe_reagents.name index",
         ["--db", cache, "--kb", str(fixtures["drifted"])], "refused_schema"),
        ("a missing recipe index",
         ["--db", cache, "--kb", str(tmp / "absent.db")], "missing_recipe_index"),
        ("a profession the index does not carry",
         base + ["--professions", "Blacksmithing"], "no_known_recipes"),
    ]


# ----------------------------------------------------------- module copies
def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, Path(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path} as a Python module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unguarded_report_source():
    """The real report with its invariant gate removed; None if the anchor moved."""
    text = REPORT_SCRIPT.read_text(encoding="utf-8")
    anchor = "    problems = verify_report(doc)\n"
    if text.count(anchor) != 1:
        return None
    return text.replace(anchor, "    problems = []\n")


# -------------------------------------------------------------------- main
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Stress the wow-auction report, refusals and source hygiene.")
    parser.add_argument("--keep", action="store_true",
                        help="leave the fixture tree for inspection")
    args = parser.parse_args(argv)

    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    def attempt(code, fn):
        try:
            fn()
        except ah_settings.Refusal as exc:
            return exc.code == code
        except Exception:  # noqa: BLE001 - any other error is the failure under test
            return False
        return False

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        fixtures = build_fixtures(tmp)
        cache, kb = str(fixtures["cache"]), str(fixtures["kb"])

        # 1. pinned replay, through the real CLI --------------------------
        out = tmp / "report.json"
        first = run_report(["--db", cache, "--kb", kb, "--out", str(out)])
        check("the report exits 0 on the pinned snapshot",
              first.returncode == 0, first.stderr[-400:])
        check("a good run writes nothing to stderr", first.stderr.strip() == "",
              first.stderr[-200:])
        document = None
        try:
            document = json.loads(first.stdout)
        except json.JSONDecodeError:
            pass
        check("stdout is one JSON report", isinstance(document, dict))
        if document is not None:
            check("the report declares wow-auction-report/1",
                  document.get("schema") == REPORT_SCHEMA, str(document.get("schema")))
            check("the report names the pinned player and market",
                  document.get("player", {}).get("character") == "canary-player"
                  and document.get("scope", {}).get("market_key") == "us:horde:2:113",
                  json.dumps(document.get("scope", {}).get("market_key")))
            check("the pinned plan has a craft verdict",
                  document.get("headline", {}).get("verdict") == "craft"
                  and document.get("headline", {}).get("crafts", 0) > 0)
            sales = document.get("sales") or {}
            check("every priced sale carries its floor and a curve",
                  bool(sales) and all(
                      "floor_unit" in block and block.get("curve")
                      for block in sales.values()), str(list(sales)))
            check("every planned sale fits inside its fast band",
                  all(block["planned_units"] <= block["fast_units"]
                      for block in sales.values()))
            problems = report_invariants(document)
            check("the document passes the suite's own invariants",
                  problems == [], "; ".join(problems[:3]))
            check("the module's verifier also passes the document",
                  auction_report.verify_report(document) == [],
                  str(auction_report.verify_report(document)[:2]))
            written = out.read_text(encoding="utf-8")
            check("the file on disk is the same document as stdout",
                  written == first.stdout)

        second = run_report(["--db", cache, "--kb", kb, "--out", str(tmp / "again.json")])
        check("two runs at the same --now are byte-identical",
              first.stdout == second.stdout)

        thin = run_report(["--db", str(fixtures["thin"]), "--kb", kb,
                           "--out", str(tmp / "thin.json")])
        thin_document = json.loads(thin.stdout) if thin.returncode == 0 else {}
        statuses = {entry["spell_id"]: entry["status"]
                    for entry in thin_document.get("candidates", [])}
        check("a thin sale book parks the potion, and the CLI still exits 0",
              thin.returncode == 0 and statuses.get(10) == "sale_depth",
              f"rc={thin.returncode} statuses={statuses}")

        # 1b. vendor economics from the client's ItemSparse ----------------
        listing = run_contract(["--db", str(fixtures["vendor_cache"]),
                                "--item", "2589", "--item", "2944",
                                "--item", "999999999"])
        rows = json.loads(listing.stdout).get("items", []) if listing.returncode == 0 else []
        by_id = {row["item_id"]: row for row in rows}
        cloth = (by_id.get(2589) or {}).get("vendor") or {}
        check("an auction item row shows the client's vendor sell price",
              cloth.get("sell_copper") == 13, json.dumps(cloth))
        check("that row also carries quality, stack size, class and the table build",
              (cloth.get("quality"), cloth.get("stackable"), cloth.get("class_id"),
               # the fixture's newest window; both fixture builds carry this row
               cloth.get("table_build")) == (1, 20, 7, "1.60.1.71140"),
              json.dumps(cloth))
        eye = (by_id.get(2944) or {}).get("vendor") or {}
        check("a table price of 0 renders as absent, never as 0g",
              eye.get("quality") == 2 and "sell_copper" not in eye
              and "buy_copper" not in eye, json.dumps(eye))
        miss = by_id.get(999999999)
        check("an id the client cannot answer has no vendor block",
              isinstance(miss, dict) and "vendor" not in miss, json.dumps(miss))

        vendor_run = run_report(["--db", str(fixtures["vendor_cache"]),
                                 "--kb", str(fixtures["vendor_kb"]),
                                 "--out", str(tmp / "vendor.json")])
        vendor_report = (json.loads(vendor_run.stdout)
                         if vendor_run.returncode == 0 else {})
        sale = (vendor_report.get("sales") or {}).get("2944") or {}
        depth_row = (vendor_report.get("depth") or {}).get("2589") or {}
        line = next((entry for entry in vendor_report.get("crafts") or []
                     if entry.get("spell_id") == 9001), {})
        reagent = next((entry for entry in line.get("reagents") or []
                        if entry.get("item_id") == 2589), {})
        check("a planned sale row carries the client's quality and no 0g price",
              (sale.get("vendor") or {}).get("quality") == 2
              and "sell_copper" not in (sale.get("vendor") or {}),
              json.dumps({k: sale.get(k) for k in ("vendor", "market_unit")}))
        check("the vendor quote never stands in for the market price",
              sale.get("market_unit") == 9000
              and sale.get("sale_unit_after_cut") == int(9000 * (1 - 0.07)),
              json.dumps({k: sale.get(k) for k in ("market_unit",
                                                   "sale_unit_after_cut")}))
        check("a reagent depth row and its craft line carry the vendor sell price",
              (depth_row.get("vendor") or {}).get("sell_copper") == 13
              and (reagent.get("vendor") or {}).get("sell_copper") == 13,
              json.dumps([depth_row.get("vendor"), reagent.get("vendor")]))
        liquidity = (vendor_report.get("liquidity") or {}).get("2944") or {}
        check("the report's liquidity row carries the same quality",
              (liquidity.get("vendor") or {}).get("quality") == 2,
              json.dumps(liquidity.get("vendor")))
        leaks = vendor_price_leaks(vendor_report)
        check("no row anywhere quotes a 0g vendor price", leaks == [],
              "; ".join(leaks[:3]))

        # The column is a table build, so every row it can price carries a block
        # — not just the first id the run happened to ask about.
        table_ids = {2589, 2944, 258882}
        rows = {}
        for group in ("depth", "sales", "liquidity"):
            for key, row in (vendor_report.get(group) or {}).items():
                rows[f"{group}[{key}]"] = (int(key), row)
        for line in vendor_report.get("crafts") or []:
            for entry in line.get("reagents") or []:
                rows[f"crafts[{line['spell_id']}].reagents[{entry['item_id']}]"] = (
                    int(entry["item_id"]), entry)
        priced = {label: item_id for label, (item_id, _row) in rows.items()
                  if item_id in table_ids}
        unpriced = sorted(label for label, item_id in priced.items()
                          if "vendor" not in rows[label][1])
        check("every report row whose item the table holds carries a vendor block",
              len(set(priced.values())) == 3 and unpriced == [],
              json.dumps({"priced_ids": sorted(set(priced.values())),
                          "unpriced_rows": unpriced}))

        # The read model asked one id at a time in one process: each gets the
        # table's own answer, and a miss the table justifies is the only None.
        ah_contract.reset_vendor_cache()
        try:
            series = [ah_contract.vendor_block(item_id)
                      for item_id in (258882, 19019, 2589, 999999999)]
        finally:
            ah_contract.reset_vendor_cache()
        check("three ids asked in sequence each return their own vendor block",
              (series[0] or {}).get("sell_copper") == 21  # 71140 moves it; 71139 says 20
              and (series[1] or {}).get("quality") == 5
              and (series[2] or {}).get("sell_copper") == 13
              and series[3] is None,
              json.dumps(series))

        # 2. refusal matrix ----------------------------------------------
        for label, extra, expected in refusal_cases(tmp, fixtures):
            proc = run_report(extra + ["--out", str(tmp / "refused.json")])
            code = None
            try:
                code = json.loads(proc.stdout).get("refused")
            except (json.JSONDecodeError, AttributeError):
                pass
            check(f"{label} refuses {expected} on exit 3, no traceback",
                  proc.returncode == 3 and code == expected
                  and "Traceback" not in proc.stderr,
                  f"rc={proc.returncode} refused={code!r} err={proc.stderr[-160:]!r}")

        # 3. no hardcoded identity in the module -------------------------
        findings = scan_paths(module_files())
        check("module code carries no pinned player, house or ruleset",
              findings == [], json.dumps(findings[:3]))
        planted = tmp / "planted.py"
        planted.write_text(
            "CHARACTER = \"douglas-falcon\"\nHOUSE = 111  # house 111\n"
            "RULESET = 2  # ruleset 2\n", encoding="utf-8", newline="")
        planted_rules = {finding["rule"] for finding in scan_paths([planted])}
        check("the scan finds a planted character literal",
              "character-literal" in planted_rules, str(planted_rules))
        check("the scan finds a planted house literal",
              "house-literal" in planted_rules, str(planted_rules))
        check("the scan finds a planted ruleset literal",
              "ruleset-literal" in planted_rules, str(planted_rules))
        real = SCRIPTS / "wow_ah_sync.py"
        copy = tmp / "wow_ah_sync.py"
        copy.write_text(real.read_text(encoding="utf-8") + "\nHOUSE = 999\n",
                        encoding="utf-8", newline="")
        check("re-adding HOUSE = 999 to a real script fails the scan",
              any(finding["rule"] == "house-literal"
                  for finding in scan_paths([copy])))

        # 4. negative controls: the crash and the gate -------------------
        cfg = ah_settings.resolve(settings_path=CANARY_SETTINGS, env={})
        moment = ah_contract.parse_now(NOW)
        snapshot = ah_contract.read(cfg, db_path=fixtures["cache"], now=moment,
                                    with_offers=True)
        check("the report refuses a double-spent plan",
              attempt("report_invariant_failed",
                      lambda: auction_report.report(cfg, snapshot, kb_path=fixtures["kb"],
                                                    ledger="fresh")))
        source = unguarded_report_source()
        check("the report's invariant gate anchor is still findable", source is not None)
        if source is not None:
            # Nest the copy: the module resolves its tree with parents[3], and a
            # copy straight in a shallow temp dir dies IndexError at import
            # (CI's /tmp is shallower than the local TMPDIR).
            copy_root = tmp / "copy"
            unguarded_path = copy_root / "a" / "b" / "auction_report_unguarded.py"
            unguarded_path.parent.mkdir(parents=True, exist_ok=True)
            unguarded_path.write_text(source, encoding="utf-8", newline="")
            unguarded = load_module(unguarded_path, "auction_report_unguarded")
            leaky = unguarded.report(cfg, snapshot, kb_path=fixtures["kb"], ledger="fresh")
            problems = report_invariants(leaky)
            check("the gate removed: this suite still rejects the bad report",
                  leaky["schema"] == REPORT_SCHEMA and problems
                  and any("fast band" in problem or "add up" in problem
                          or "double-spent" in problem or "not equal" in problem
                          for problem in problems), "; ".join(problems[:3]))

        # 5. the docs that describe the contract -------------------------
        recipe = RECIPE_DOC.read_text(encoding="utf-8") if RECIPE_DOC.is_file() else ""
        check("the recipe names the report, the suite and the schema",
              all(token in recipe for token in
                  ("auction_report.py", "auction_stress.py", REPORT_SCHEMA)))
        changelog = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.is_file() else ""
        # The two newest sections: [Unreleased] and the release under it. While a
        # change is pending the description sits in [Unreleased]; a release cut
        # moves it under the version heading and leaves [Unreleased] empty, so
        # reading only the first section would fail on a tree where the entry is
        # present and shipped. Deleting the entry still fails both.
        newest = re.findall(r"^## \[[^\]]+\][^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)[:2]
        documented = any("auction_report.py" in section and "auction_stress.py" in section
                         for section in newest)
        check("CHANGELOG names the report and the suite (newest section)",
              documented)

        if args.keep:
            print(f"\nfixtures kept under {tmp}")

    if failures:
        print(f"\nstress FAILED: {len(failures)} failure(s)")
        for line in failures:
            print(f"  - {line}")
        return 1
    print("stress ok — every check passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
