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
FIXTURES = ROOT / "testing/fixtures/auction-report"
CANARY_SETTINGS = ROOT / "testing/fixtures/auction-settings/settings-canary.json"
RECIPE_DOC = MODULE_ROOT / "recipe/auction-player-report.md"
CHANGELOG = ROOT / "CHANGELOG.md"
NOW = "2026-12-03T00:10:00Z"
TIMEOUT = 180

sys.path.insert(0, str(SCRIPTS))

import ah_contract  # noqa: E402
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
        unreleased = (changelog.split("## [Unreleased]", 1)[1].split("\n## ", 1)[0]
                      if "## [Unreleased]" in changelog else "")
        check("CHANGELOG [Unreleased] names the report and the suite",
              "auction_report.py" in unreleased and "auction_stress.py" in unreleased)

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
