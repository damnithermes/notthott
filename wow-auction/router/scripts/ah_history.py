#!/usr/bin/env python3
"""ah_history.py — what a price actually did, and what my auctions sold for.

The addon dump records an AH visit as `auctions`: `prices` is keyed by item name
and each row carries `seen[] = {at, minBuyout}` — a real price series inside one
capture — plus `listings` (per-item listing count) and `id`. `owned[]` carries the
player's own auctions with `sold`, `buyout` and `timeLeftSeconds`. No Blizzard API
returns a price over time or your own sale outcome; TSM is vendor prices and the
KB is a static `items.buy_price_copper`. This reader answers both from one
committed, hand-extracted capture window at
`wow-character/<slug>/<given>-auctions.json`. No importer writes that file yet:
automatic ingest of the section for every dump is a separate increment, and the
changelog fragment for this capability says so.

The site ships this capability CLI-first (route is an em dash in
`wow-site/CAPABILITIES.md`): there is no visitor surface yet, so
`testing/capability_gate.py` holds the row to this script's `--self-test`, and
`testing/price_history_gate.py` consumes the `--json` output.

Stdlib only; read-only over the state files; no clock in the logic. Every age is
read from the section's own `capturedAt`, never `dumpedAt` and never `now()`.
Window sections are carried forward from an earlier dump, so a window can be
older than the file that carries it — the `observed_at` field names which stamp
the number came from.

Run:
  python3 wow-auction/router/scripts/ah_history.py [--input F | --state-root D] [--item ID] [--json]
  python3 wow-auction/router/scripts/ah_history.py --self-test
  python3 wow-auction/router/scripts/ah_history.py --replay testing/fixtures/price-history/expected.json
  python3 wow-auction/router/scripts/ah_history.py --check-bindings
  python3 wow-auction/router/scripts/ah_history.py --header
  python3 wow-auction/router/scripts/ah_history.py --deopt

Exit 0 rows, 1 none (data present, no matching rows), 2 usage / named gap /
failed gate. An empty capture (no `prices` and no `owned`) is a named gap, not
"no rows exist"; a filtered miss with `--item` still exits 1. A gate that passes
exits 0 even when the normal output is findings.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

SCHEMA = "wow-auction-price-history/1"
AGE_FIELD = "capturedAt"

# The reads and writes of the answer. `item_filter` is a request read: it MUST
# vary with --item, or the tool answers every caller with one hardcoded window
# (the SkillCache failure). `input_files` is a source read: more captures means
# more rows. check_writes() fails when a row's fields drift from this table.
BINDINGS = {
    "reads": {
        "state_root": {"kind": "source", "varies": False,
                       "why": "the checkout resolves from its own location, not a second checkout"},
        "input_files": {"kind": "source", "varies": True,
                        "why": "each captured <given>-auctions.json is a window of observations"},
        "item_filter": {"kind": "request", "varies": True,
                        "why": "--item narrows both price history and own-sale outcomes to one id"},
    },
    "writes": {
        "price_rows": ["dataset", "item_id", "name", "minBuyout_copper", "seen",
                       "first_seen_at", "last_seen_at", "window_seconds", "listings",
                       "quantity", "source", "observed_at", "age_field"],
        "outcome_rows": ["dataset", "item_id", "name", "buyout_copper", "sold",
                         "count", "timeLeftSeconds", "observed_at", "age_field"],
    },
}

PRICE_FIELDS = tuple(BINDINGS["writes"]["price_rows"])
OUTCOME_FIELDS = tuple(BINDINGS["writes"]["outcome_rows"])


def repo_root() -> Path:
    env = os.environ.get("NOTTHOTT_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parents[3]


def default_state_root() -> Path:
    return repo_root() / "wow-character"


def rel(path: Path) -> str:
    """A repo-relative path for the header, never a literal home path."""
    try:
        return str(path.resolve().relative_to(repo_root()))
    except ValueError:
        return path.name


def discover(state_root: Path) -> list[Path]:
    """Every `<given>-auctions.json` under the state root, sorted by path.

    Deterministic order is stated here: primarily path string (which carries the
    character slug), never directory iteration order.
    """
    if not state_root.is_dir():
        return []
    return sorted((p for p in state_root.glob("*/*-auctions.json") if p.is_file()),
                  key=lambda p: str(p))


def resolve_files(args) -> list[Path]:
    if args.input:
        p = Path(args.input).expanduser()
        if not p.is_file():
            return []
        return [p.resolve()]
    root = Path(args.state_root).expanduser().resolve() if args.state_root else default_state_root()
    return discover(root)


def iso(epoch) -> str:
    """An ISO instant from the data's own epoch; no clock is read."""
    try:
        return datetime.datetime.fromtimestamp(int(epoch),
                                               datetime.timezone.utc).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return "unrecorded"


def load_section(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        doc = json.load(handle)
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name}: auctions capture is not a JSON object")
    return doc


def price_rows(section: dict, dataset: str, item_filter) -> list[dict]:
    prices = section.get("prices") or {}
    captured = section.get("capturedAt")
    rows = []
    for name, entry in prices.items():
        if not isinstance(entry, dict):
            continue
        item_id = entry.get("id")
        if item_filter is not None and str(item_id) != str(item_filter):
            continue
        seen = [s for s in (entry.get("seen") or []) if isinstance(s, dict)]
        seen.sort(key=lambda s: (int(s.get("at") or 0), int(s.get("minBuyout") or 0)))
        series = [{"at": int(s.get("at") or 0),
                   "minBuyout": int(s.get("minBuyout") or 0)} for s in seen]
        first = series[0]["at"] if series else int(entry.get("seenAt") or 0)
        last = series[-1]["at"] if series else int(entry.get("seenAt") or 0)
        rows.append({
            "dataset": dataset,
            "item_id": item_id,
            "name": entry.get("name") or name,
            "minBuyout_copper": int(entry.get("minBuyout") or 0),
            "seen": series,
            "first_seen_at": first,
            "last_seen_at": last,
            "window_seconds": last - first,
            "listings": entry.get("listings"),
            "quantity": entry.get("quantity"),
            "source": entry.get("source"),
            "observed_at": captured,
            "age_field": AGE_FIELD,
        })
    # Exact copper, then recency (newest last_seen_at first), then item id.
    rows.sort(key=lambda r: (r["minBuyout_copper"], -r["last_seen_at"],
                             int(r["item_id"] or 0)))
    return rows


def outcome_rows(section: dict, dataset: str, item_filter) -> list[dict]:
    owned = section.get("owned") or []
    if isinstance(owned, dict):
        owned = list(owned.values())
    captured = section.get("capturedAt")
    rows = []
    for entry in owned:
        if not isinstance(entry, dict):
            continue
        item_id = entry.get("id")
        if item_filter is not None and str(item_id) != str(item_filter):
            continue
        rows.append({
            "dataset": dataset,
            "item_id": item_id,
            "name": entry.get("name"),
            "buyout_copper": int(entry.get("buyout") or 0),
            "sold": bool(entry.get("sold")),
            "count": int(entry.get("count") or 0),
            "timeLeftSeconds": int(entry.get("timeLeftSeconds") or 0),
            "observed_at": captured,
            "age_field": AGE_FIELD,
        })
    # Cheapest buyout, then longest time left, then item id.
    rows.sort(key=lambda r: (r["buyout_copper"], -r["timeLeftSeconds"],
                             int(r["item_id"] or 0)))
    return rows


def check_writes(prices: list[dict], outcomes: list[dict]) -> None:
    for row in prices:
        if tuple(row.keys()) != PRICE_FIELDS:
            raise ValueError(f"price row fields drifted from BINDINGS: {sorted(row)}")
    for row in outcomes:
        if tuple(row.keys()) != OUTCOME_FIELDS:
            raise ValueError(f"outcome row fields drifted from BINDINGS: {sorted(row)}")


def document(files: list[Path], item_filter) -> dict:
    prices: list[dict] = []
    outcomes: list[dict] = []
    observed: list[int] = []
    for path in files:
        section = load_section(path)
        dataset = path.parent.name
        prices.extend(price_rows(section, dataset, item_filter))
        outcomes.extend(outcome_rows(section, dataset, item_filter))
        cap = section.get("capturedAt")
        if isinstance(cap, (int, float)):
            observed.append(int(cap))
    prices.sort(key=lambda r: (r["minBuyout_copper"], -r["last_seen_at"],
                               r["dataset"], int(r["item_id"] or 0)))
    outcomes.sort(key=lambda r: (r["buyout_copper"], -r["timeLeftSeconds"],
                                 r["dataset"], int(r["item_id"] or 0)))
    check_writes(prices, outcomes)
    newest = iso(max(observed)) if observed else "unrecorded"
    header = {
        "source": ", ".join(rel(p) for p in files) if files else "no capture in state root",
        "build": SCHEMA,
        "generated_at": newest,
        "content_checked_at": newest,
        "age_basis": "capturedAt (never dumpedAt, never a clock)",
        "counts": {
            "price_items": len(prices),
            "owned_rows": len(outcomes),
            "sold": sum(1 for r in outcomes if r["sold"]),
            "multi_seen": sum(1 for r in prices if len(r["seen"]) > 1),
        },
        "bindings": {
            "item_filter": item_filter,
            "input_files": [rel(p) for p in files],
        },
    }
    return {"header": header, "price_rows": prices, "outcome_rows": outcomes}


# --- deoptimization: every stage names itself, so a repair targets one step ---
def step(ctx: dict, name: str, fn, *args):
    try:
        result = fn(*args)
        ctx["proven"].append(name)
        return result
    except Exception as exc:  # noqa: BLE001 — the diagnostic is the deliverable
        ctx["failed"] = {"step": name, "error": f"{type(exc).__name__}: {exc}",
                         "bindings": ctx.get("bindings_used", {}),
                         "proven": list(ctx["proven"])}
        raise


def plan() -> dict:
    return {"schema": SCHEMA, "bindings": BINDINGS,
            "steps": ["resolve_files", "load_section", "price_rows",
                      "outcome_rows", "check_writes", "header"],
            "ordering": {
                "price_rows": "exact copper, then recency (-last_seen_at), then dataset, then item id",
                "outcome_rows": "cheapest buyout, then longest time left, then dataset, then item id",
            }}


# --- gates -------------------------------------------------------------------
def _synthetic_capture(path: Path, item_id: int, buyout: int) -> None:
    path.write_text(json.dumps({
        "capturedAt": 1796005022,
        "prices": {"Thing": {"id": item_id, "name": "Thing", "minBuyout": buyout,
                              "seen": [{"at": 1795997883, "minBuyout": buyout + 1},
                                       {"at": 1796004957, "minBuyout": buyout}],
                              "seenAt": 1796004957, "listings": 3,
                              "quantity": 47, "source": "commodity"}},
        "owned": [{"id": item_id, "name": "Thing", "buyout": buyout,
                   "sold": True, "count": 1, "timeLeftSeconds": 3568}],
    }, indent=1) + "\n", encoding="utf-8")


def self_test() -> int:
    """Hermetic proof: constructs its own fixture, then corrupts it."""
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-auctions.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, 4601, 114)
        a = document([f1], None)
        b = document([f1], None)
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), \
            "two runs are not byte-identical"
        checks += 1
        pr = a["price_rows"]
        assert len(pr) == 1 and pr[0]["item_id"] == 4601, "price row lost"
        assert pr[0]["window_seconds"] == 7074, "window computed from the wrong stamp"
        assert pr[0]["observed_at"] == 1796005022 and pr[0]["age_field"] == "capturedAt", \
            "age did not come from capturedAt"
        checks += 3
        oc = a["outcome_rows"]
        assert len(oc) == 1 and oc[0]["sold"] is True and oc[0]["buyout_copper"] == 114, \
            "own-sale outcome lost"
        checks += 1
        # A request read must vary: --item on a different id changes the answer.
        c = document([f1], 99999999)
        assert c["price_rows"] == [] and c["outcome_rows"] == [], \
            "item_filter is hardcoded; every caller sees the same window"
        checks += 1
        # A source read must vary: a second capture adds rows.
        f2 = root / "elan-sleazebagano" / "elan-auctions.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, 7067, 3299)
        d = document([f1, f2], None)
        assert len(d["price_rows"]) == 2 and len(d["outcome_rows"]) == 2, \
            "input_files is hardcoded; a second capture changed nothing"
        checks += 1
        # Planted defect: corrupt one price. The reader must move, so a replay
        # built from these rows cannot pass over a wrong minBuyout silently.
        corrupt = json.loads(f1.read_text(encoding="utf-8"))
        corrupt["prices"]["Thing"]["minBuyout"] = 999999
        f1.write_text(json.dumps(corrupt, indent=1) + "\n", encoding="utf-8")
        e = document([f1], None)
        assert e["price_rows"][0]["minBuyout_copper"] == 999999, \
            "planted defect did not reach the answer (blinded reader)"
        checks += 1
        # Empty case refuses with a named gap, never "no rows exist".
        assert discover(root / "no-such-root") == [], "empty-state probe mis-shaped"
        checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died (price-corruption reached the answer)")
    return 0


def replay(expectation_path: Path, files: list[Path]) -> int:
    if not expectation_path.is_file():
        print(f"replay: cannot open expectation {expectation_path}", file=sys.stderr)
        return 2
    exp = json.loads(expectation_path.read_text(encoding="utf-8"))
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    doc = document(files, None)
    got_counts = doc["header"]["counts"]
    if got_counts != exp["expected_counts"]:
        print(f"replay: counts differ: {got_counts} != {exp['expected_counts']}",
              file=sys.stderr)
        return 1
    by_id = {r["item_id"]: r for r in doc["price_rows"]}
    for want in exp["expected_price_rows"]:
        got = by_id.get(want["item_id"])
        if got != want:
            print(f"replay: price row {want['item_id']} differs:\n got {got}\nwant {want}",
                  file=sys.stderr)
            return 1
    by_id = {r["item_id"]: r for r in doc["outcome_rows"]}
    for want in exp["expected_outcome_rows"]:
        got = by_id.get(want["item_id"])
        if got != want:
            print(f"replay: outcome row {want['item_id']} differs:\n got {got}\nwant {want}",
                  file=sys.stderr)
            return 1
    n = (len(exp["expected_price_rows"]) + len(exp["expected_outcome_rows"]) + 1)
    print(f"replay: PASS {n} hand-checked case(s) over {got_counts['price_items']} price row(s)")
    return 0


def check_bindings() -> int:
    """Prove each `varies: True` read actually moves the answer."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-auctions.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, 4601, 114)
        base = json.dumps(document([f1], None), sort_keys=True)
        sent = json.dumps(document([f1], 4601), sort_keys=True)
        assert base != sent, "item_filter (request) is bound to a constant"
        f2 = root / "elan-sleazebagano" / "elan-auctions.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, 7067, 3299)
        more = json.dumps(document([f1, f2], None), sort_keys=True)
        assert base != more, "input_files (source) is bound to a constant"
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def human(doc: dict) -> str:
    h = doc["header"]
    c = h["counts"]
    lines = [f"{SCHEMA}  source={h['source']}",
             f"observed {h['generated_at']} (age from {h['age_basis']})",
             (f"{c['price_items']} price item(s), {c['multi_seen']} with a >1 "
              f"observation series; {c['owned_rows']} own auction(s), {c['sold']} sold"),
             ""]
    for r in doc["price_rows"]:
        series = ", ".join(f"{s['minBuyout']}c@{s['at']}" for s in r["seen"])
        lines.append(f"item {r['item_id']} {r['name']}: now {r['minBuyout_copper']}c "
                     f"(`minBuyout`); seen [{series}]; window {r['window_seconds']}s; "
                     f"listings={r['listings']} (`listings`); observed_at={r['observed_at']} "
                     f"({r['age_field']}) [{r['dataset']}]")
    lines.append("")
    for r in doc["outcome_rows"]:
        lines.append(f"own {r['item_id']} {r['name']}: buyout {r['buyout_copper']}c "
                     f"(`buyout`); sold={r['sold']} (`sold`); count={r['count']} "
                     f"(`count`); timeLeftSeconds={r['timeLeftSeconds']} "
                     f"(`timeLeftSeconds`); observed_at={r['observed_at']} "
                     f"({r['age_field']}) [{r['dataset']}]")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="ah_history.py — price history and own-sale outcomes")
    ap.add_argument("--input", help="one <given>-auctions.json capture")
    ap.add_argument("--state-root", help="directory of <slug>/<given>-auctions.json (default: checkout wow-character/)")
    ap.add_argument("--item", help="filter to one item id")
    ap.add_argument("--json", action="store_true", help="print the document, write nothing")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", help="compare against a hand-checked expectation JSON")
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true", help="print the provenance header as JSON")
    ap.add_argument("--deopt", action="store_true", help="print the run plan / failure diagnostic")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.deopt:
        print(json.dumps(plan(), indent=2, sort_keys=True))
        return 0
    if args.replay:
        files = resolve_files(args)
        if not files:
            print("replay: no captured <given>-auctions.json in the state root", file=sys.stderr)
            return 2
        return replay(Path(args.replay).expanduser(), files)

    ctx = {"proven": [], "bindings_used": {"item_filter": args.item,
                                            "input_files": "resolved"}}
    try:
        files = step(ctx, "resolve_files", resolve_files, args)
        if not files:
            print("ah_history: no captured <given>-auctions.json in the state root "
                  "(named gap: no auctions capture)", file=sys.stderr)
            return 2
        doc = step(ctx, "document", document, files, args.item)
        if not doc["price_rows"] and not doc["outcome_rows"] and args.item is None:
            print("ah_history: empty auctions capture "
                  "(named gap: no prices or owned in the section)", file=sys.stderr)
            return 2
    except Exception as exc:  # noqa: BLE001
        print("ah_history: deopt " + json.dumps(ctx.get("failed", {}), sort_keys=True)
              + f" — {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.header:
        print(json.dumps({"header": doc["header"]}, sort_keys=True))
        return 0
    if args.json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        print(human(doc))
    return 0 if (doc["price_rows"] or doc["outcome_rows"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
