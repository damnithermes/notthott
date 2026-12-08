#!/usr/bin/env python3
"""wow_price_supply.py — cheapest listed unit price and supply in one snapshot.

A labelled single-window snapshot answer for one item: the cheapest listed
unit price in the current snapshot cache, beside the listing sample behind it
(listing rows and units), the snapshot's own retrieval stamp and its age at
the reference instant, and the market scope the cache was written for. The
cache holds exactly one window — the writer replaces it wholesale — so this
reader states that window and no other. It prints no direction-of-movement,
central-tendency, or completed-sale claim, and its self-test greps every
rendered output for the banned claim words (trend, rising, stable, average,
sold for) so a future edit cannot smuggle one in.

Reads go through the one contract reader (`ah_contract.py`) over the scope
`ah_settings.py` resolves; this script opens no cache itself. Money formats
through `ah_money.py`, the module's one copper conversion. Read-only; two
runs over the same cache at the same `--now` are byte-identical.

Run:
  python3 wow-auction/router/scripts/wow_price_supply.py 4601
  python3 wow-auction/router/scripts/wow_price_supply.py 4601 --json
  python3 wow-auction/router/scripts/wow_price_supply.py 4601 --now 2026-12-03T00:10:00Z
  python3 wow-auction/router/scripts/wow_price_supply.py --self-test
  python3 wow-auction/router/scripts/wow_price_supply.py --replay testing/fixtures/price-supply/expected.json
  python3 wow-auction/router/scripts/wow_price_supply.py --check-bindings
  python3 wow-auction/router/scripts/wow_price_supply.py 4601 --header
  python3 wow-auction/router/scripts/wow_price_supply.py --deopt

Scope flags are the shared ones (`--settings`, `--region`, `--faction`,
`--house`, ...; CLI > WOW_AUCTION_* env > committed defaults). `--db` names
a snapshot cache instead of the resolved default (fixtures and replays).

Exit 0 answer printed, 2 usage, 3 refused (named code; zero listings in the
snapshot refuses `zero_listings`, stating the snapshot stamp and the zero
count, and prints no price).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import ah_contract
import ah_money
import ah_settings

SCHEMA = "wow-auction-price-supply/1"

# The reads and writes of the answer. `item_id` is a request read: it MUST
# vary with the caller's item, or the tool answers every caller with one
# hardcoded item. `input_db` is a source read: a different snapshot cache is
# a different window. Declared here and echoed by --header/--deopt so the
# basis of an answer is inspectable; the consuming gate holds its own copy.
BINDINGS = {
    "reads": {
        "item_id": {"kind": "request", "varies": True,
                    "why": "the positional item id selects the one item priced"},
        "input_db": {"kind": "source", "varies": True,
                     "why": "each ah_cache.db is one captured snapshot window"},
        "settings_scope": {"kind": "source", "varies": False,
                           "why": "market scope resolves through ah_settings, not a literal here"},
    },
    "writes": {
        "document": ["ok", "schema", "item_id", "min_unit_copper", "min_unit",
                     "listings", "units", "snapshot", "scope"],
    },
}

REPLAY_NOW = "2026-12-03T00:10:00Z"
REPLAY_ITEM = 1000

# Claim words this output must never carry. The self-test greps the human
# rendering, the JSON document, and the refusal rendering for each pattern.
BANNED = re.compile(r"\b(?:trend\w*|rising|stable|average)\b|\bsold\s+for\b",
                    re.IGNORECASE)


def _scope_block(cfg: dict, market_key: str) -> dict:
    market = cfg["market"]
    return {
        "region": market.get("region"),
        "faction": market.get("faction"),
        "ruleset": market.get("ruleset"),
        "house": market.get("house"),
        "realm": market.get("realm") or "unrecorded",
        "market_key": market_key,
    }


def _snapshot_block(snap) -> dict:
    fresh = snap.data["freshness"]
    stamp = fresh["retrieved_at"]
    moment = ah_contract.parse_stamp(stamp, "meta.retrieved_at")
    return {
        "retrieved_at": moment.isoformat(),
        "retrieved_at_stamp": stamp,
        "age_seconds": int(fresh["age_seconds"]),
        "now": fresh["now"],
        "oldest_source": fresh["oldest_source"],
        "market_key": snap.data["scope"]["market_key"],
    }


def document(cfg: dict, item_id: int, db_path=None, now=None,
             max_age_minutes=None) -> dict:
    """The single-snapshot document for one item, or a refusal document.

    Scope/snapshot refusals from the contract reader propagate as
    `ah_settings.Refusal`; a snapshot with no listing for the item becomes
    a `zero_listings` refusal document (the caller maps it to exit 3).
    """
    snap = ah_contract.read(cfg, db_path=db_path, now=now,
                            max_age_minutes=max_age_minutes,
                            item_ids=[item_id])
    block = next(b for b in snap.data["items"] if b["item_id"] == item_id)
    snapshot = _snapshot_block(snap)
    scope = _scope_block(cfg, snapshot["market_key"])
    if not block["listings"]:
        return {
            "ok": False,
            "refused": "zero_listings",
            "detail": (f"item {item_id} has listings=0 in snapshot "
                       f"{snapshot['retrieved_at']}"),
            "schema": SCHEMA,
            "item_id": item_id,
            "listings": 0,
            "snapshot": snapshot,
            "scope": scope,
        }
    cheapest = int(block["min_unit"])
    return {
        "ok": True,
        "schema": SCHEMA,
        "item_id": item_id,
        "min_unit_copper": cheapest,
        "min_unit": ah_money.format_copper(cheapest),
        "listings": int(block["listings"]),
        "units": int(block["units"]),
        "snapshot": snapshot,
        "scope": scope,
    }


def refusal_document(exc: ah_settings.Refusal) -> dict:
    return {"ok": False, "refused": exc.code, "detail": exc.detail,
            "schema": SCHEMA}


def human(doc: dict) -> str:
    if not doc.get("ok"):
        snap = doc.get("snapshot") or {}
        if doc.get("refused") == "zero_listings":
            return (f"refused zero_listings: item {doc['item_id']} has "
                    f"listings=0 in snapshot {snap.get('retrieved_at')} "
                    f"(age {snap.get('age_seconds')}s at {snap.get('now')}); "
                    f"no listed price is stated")
        return f"refused {doc.get('refused')}: {doc.get('detail')}"
    snap = doc["snapshot"]
    scope = doc["scope"]
    return "\n".join([
        f"{SCHEMA}  item {doc['item_id']}",
        (f"cheapest listed unit price in this snapshot: "
         f"{doc['min_unit_copper']}c ({doc['min_unit']}); "
         f"listings={doc['listings']} (`listings`); "
         f"units={doc['units']} (`units`)"),
        (f"snapshot {snap['retrieved_at']} "
         f"(age {snap['age_seconds']}s at {snap['now']}); "
         f"market {snap['market_key']}"),
        (f"scope region={scope['region']} faction={scope['faction']} "
         f"ruleset={scope['ruleset']} house={scope['house']} "
         f"realm={scope['realm']}"),
        "single snapshot only: no earlier window is read",
    ])


def _rendered(doc: dict) -> str:
    """Every surface a caller can read, joined for the banned-word grep."""
    return (human(doc) + "\n"
            + json.dumps(doc, indent=1, sort_keys=True) + "\n"
            + json.dumps(doc, sort_keys=True))


def self_test() -> int:
    """Hermetic proof over the committed snapshot canary, then corrupt it."""
    checks = 0
    root = Path(__file__).resolve().parents[3]
    fixture_tables = root / "testing/fixtures/client-build/read"
    installed = ah_contract.CLIENT_TABLES
    ah_contract.CLIENT_TABLES = fixture_tables
    ah_contract.reset_vendor_cache()
    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS,
                              env={})
    now = "2026-12-03T00:10:00Z"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db = ah_contract.build_fixture(ah_contract.load_fixture(),
                                           tmp_path / "canary.db")
            doc = document(cfg, 1000, db_path=db, now=now)
            assert doc["ok"] is True, doc
            checks += 1
            assert doc["min_unit_copper"] == 300, doc
            assert doc["listings"] == 4 and doc["units"] == 20, doc
            checks += 2
            assert doc["min_unit"] == ah_money.format_copper(300) == "0g 3s 0c", doc
            checks += 1
            assert doc["snapshot"]["age_seconds"] == 600, doc["snapshot"]
            assert doc["snapshot"]["retrieved_at"] == "2026-12-03T00:00:00+00:00", doc["snapshot"]
            checks += 2
            assert doc["scope"]["market_key"] == doc["snapshot"]["market_key"], doc
            checks += 1
            again = document(cfg, 1000, db_path=db, now=now)
            assert _rendered(doc) == _rendered(again), "two runs differ"
            checks += 1

            # Zero listings: refuse by name, stating stamp and zero count,
            # and state no price.
            zero = document(cfg, 9999, db_path=db, now=now)
            assert zero["ok"] is False and zero["refused"] == "zero_listings", zero
            assert zero["listings"] == 0, zero
            assert "min_unit_copper" not in zero, zero
            checks += 3
            zero_text = human(zero)
            assert "listings=0" in zero_text, zero_text
            assert zero["snapshot"]["retrieved_at"] in zero_text, zero_text
            checks += 2

            # Banned claim language: no rendered surface may carry it.
            for surface in (_rendered(doc), _rendered(zero),
                            _rendered(refusal_document(
                                ah_settings.Refusal("stale_snapshot", "stale")))):
                hit = BANNED.search(surface)
                assert hit is None, f"banned language {hit.group(0)!r} in output"
                checks += 1

            # Planted defect: corrupt the cheapest price in the canary. The
            # answer must move and name the corrupted value.
            payload = copy.deepcopy(ah_contract.load_fixture())
            book = [r for r in payload["listings"] if r[0] == 1000]
            assert min(r[1] for r in book) == 300, book
            for row in book:
                row[1] = 999999
            bad_db = ah_contract.build_fixture(payload, tmp_path / "corrupt.db")
            bad = document(cfg, 1000, db_path=bad_db, now=now)
            assert bad["min_unit_copper"] == 999999, bad
            assert "999999" in human(bad), human(bad)
            checks += 2
            assert BANNED.search(_rendered(bad)) is None, _rendered(bad)
            checks += 1

            # The CLI itself: positional id answers, zero listings refuses.
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("WOW_AUCTION_")}
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            base = [sys.executable, str(Path(__file__).resolve()),
                    "--settings", str(ah_settings.CANARY_SETTINGS),
                    "--db", str(db), "--now", now]
            done = subprocess.run(base + ["1000", "--json"], cwd=str(root),
                                  capture_output=True, text=True, env=env,
                                  timeout=120)
            assert done.returncode == 0, done.stderr[-400:]
            cli_doc = json.loads(done.stdout)
            assert cli_doc["min_unit_copper"] == 300, cli_doc
            checks += 2
            assert BANNED.search(done.stdout + done.stderr) is None
            checks += 1
            refused = subprocess.run(base + ["9999"], cwd=str(root),
                                     capture_output=True, text=True, env=env,
                                     timeout=120)
            assert refused.returncode == 3, refused.returncode
            combined = refused.stdout + refused.stderr
            assert "zero_listings" in combined and "listings=0" in combined, combined
            checks += 2
            assert BANNED.search(combined) is None, combined
            checks += 1
    finally:
        ah_contract.CLIENT_TABLES = installed
        ah_contract.reset_vendor_cache()
    print(f"self-test: {checks} checks passed; corrupted price named in output")
    return 0


def plan() -> dict:
    return {"schema": SCHEMA, "bindings": BINDINGS,
            "steps": ["resolve_scope", "ah_contract.read", "item_block",
                      "snapshot_block", "scope_block"],
            "ordering": {"document": "one item per call; cheapest listed unit price"}}


def header_of(doc: dict, item_id, db_path=None) -> dict:
    snap = doc.get("snapshot") or {}
    return {
        "source": "ah_cache snapshot via ah_contract.read",
        "build": SCHEMA,
        "generated_at": snap.get("retrieved_at", "unrecorded"),
        "content_checked_at": snap.get("now", "unrecorded"),
        "age_basis": "meta.retrieved_at vs the --now reference instant",
        "scope": doc.get("scope", {}),
        "bindings": {"item_id": item_id, "input_db": str(db_path) if db_path else "db_paths.AH_DB"},
    }


def _canary_document(item_id: int, db_path):
    """document() over the committed canary at the pinned instant."""
    root = Path(__file__).resolve().parents[3]
    fixture_tables = root / "testing/fixtures/client-build/read"
    installed = ah_contract.CLIENT_TABLES
    ah_contract.CLIENT_TABLES = fixture_tables
    ah_contract.reset_vendor_cache()
    try:
        cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
        return document(cfg, item_id, db_path=db_path, now=REPLAY_NOW)
    finally:
        ah_contract.CLIENT_TABLES = installed
        ah_contract.reset_vendor_cache()


def replay(expectation_path: Path) -> int:
    if not expectation_path.is_file():
        print(f"replay: cannot open expectation {expectation_path}", file=sys.stderr)
        return 2
    exp = json.loads(expectation_path.read_text(encoding="utf-8"))
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        db = ah_contract.build_fixture(ah_contract.load_fixture(),
                                       Path(tmp) / "canary.db")
        doc = _canary_document(REPLAY_ITEM, db)
    if doc.get("ok") is not True:
        print(f"replay: canary document refused: {doc}", file=sys.stderr)
        return 1
    want = exp["expected"]
    got = {
        "item_id": doc["item_id"],
        "min_unit_copper": doc["min_unit_copper"],
        "listings": doc["listings"],
        "units": doc["units"],
        "snapshot_retrieved_at": doc["snapshot"]["retrieved_at"],
        "age_seconds": doc["snapshot"]["age_seconds"],
        "market_key": doc["snapshot"]["market_key"],
        "scope": doc["scope"],
    }
    if got != want:
        print(f"replay: document differs:\n got {got}\nwant {want}", file=sys.stderr)
        return 1
    print(f"replay: PASS hand-checked expectation over item {REPLAY_ITEM} "
          f"({doc['listings']} listings behind {doc['min_unit_copper']}c)")
    return 0


def check_bindings() -> int:
    """Prove each `varies: True` read actually moves the answer."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        db = ah_contract.build_fixture(ah_contract.load_fixture(),
                                       tmp_path / "canary.db")
        base = _canary_document(REPLAY_ITEM, db)
        sent = _canary_document(9999, db)
        assert base.get("ok") is True and sent.get("ok") is False, \
            "item_id (request) is bound to a constant"
        payload = copy.deepcopy(ah_contract.load_fixture())
        for row in payload["listings"]:
            if row[0] == REPLAY_ITEM:
                row[1] = 999999
        bad_db = ah_contract.build_fixture(payload, tmp_path / "corrupt.db")
        moved = _canary_document(REPLAY_ITEM, bad_db)
        assert moved["min_unit_copper"] != base["min_unit_copper"], \
            "input_db (source) is bound to a constant"
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def _emit(doc: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    elif doc.get("ok"):
        print(human(doc))
    else:
        print(human(doc), file=sys.stderr)
    return 0 if doc.get("ok") else 3


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="wow_price_supply.py — cheapest listed price and supply "
                    "in the single current snapshot, labelled with its "
                    "stamp, age and scope")
    parser.add_argument("item_id", nargs="?", type=int,
                        help="item id to price from the snapshot")
    parser.add_argument("--db", metavar="PATH",
                        help="snapshot cache path (default: resolved AH cache)")
    parser.add_argument("--now", metavar="ISO",
                        help="reference instant for the snapshot age "
                             "(default: current time)")
    parser.add_argument("--max-age-minutes", type=int, metavar="N",
                        help="freshness bound in minutes (default: contract "
                             "default); past it the snapshot refuses by name")
    parser.add_argument("--json", action="store_true",
                        help="print the document as JSON")
    parser.add_argument("--self-test", action="store_true",
                        help="run the hermetic self-test and exit")
    parser.add_argument("--replay", metavar="PATH",
                        help="compare the canary document against a hand-checked expectation")
    parser.add_argument("--check-bindings", action="store_true",
                        help="prove each varying read reaches the answer")
    parser.add_argument("--header", action="store_true",
                        help="print the provenance header for the document as JSON")
    parser.add_argument("--deopt", action="store_true",
                        help="print the run plan (bindings and steps) as JSON")
    ah_settings.add_arguments(parser)
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.deopt:
        print(json.dumps(plan(), indent=2, sort_keys=True))
        return 0
    if args.replay:
        return replay(Path(args.replay).expanduser())
    if args.header and args.item_id is None:
        with tempfile.TemporaryDirectory() as tmp:
            db = ah_contract.build_fixture(ah_contract.load_fixture(),
                                           Path(tmp) / "canary.db")
            doc = _canary_document(REPLAY_ITEM, db)
        print(json.dumps({"header": header_of(
            doc, REPLAY_ITEM,
            "testing/fixtures/ah-contract/snapshot-canary.json (materialised)")},
            indent=1, sort_keys=True))
        return 0 if doc.get("ok") else 3
    if args.item_id is None:
        parser.error("ITEM_ID is required (or pass --self-test)")
    if args.item_id <= 0:
        print(f"wow_price_supply: item id must be positive, got {args.item_id}",
              file=sys.stderr)
        return 2
    try:
        cfg = ah_settings.resolve_from_args(args)
        doc = document(cfg, args.item_id, db_path=args.db, now=args.now,
                       max_age_minutes=args.max_age_minutes)
    except ah_settings.Refusal as exc:
        return _emit(refusal_document(exc), args.json)
    except (TypeError, ValueError) as exc:
        print(f"wow_price_supply: refused bad_now: {exc}", file=sys.stderr)
        return 2
    if args.header:
        print(json.dumps({"header": header_of(doc, args.item_id, args.db)},
                         indent=1, sort_keys=True))
        return 0 if doc.get("ok") else 3
    return _emit(doc, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
