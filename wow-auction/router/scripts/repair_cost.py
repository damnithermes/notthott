#!/usr/bin/env python3
"""repair_cost.py — what a repair costs, and where I can repair.

The addon dump records every merchant window a character opened as `vendors`,
keyed by NPC name. Each window carries `canRepair`, and a repair-capable one
also carries `repairCostCopper`: the bill at that vendor, at that moment. A
full-durability character records 0, so zero means "nothing to repair at
capture", not "free" — the reader says so by name. A vendor that cannot repair
carries no bill at all, and the reader never invents one. Every window keeps
its own `capturedAt`; the enclosing dump block keeps `dumpedAt`. Window
sections are carried forward from an earlier dump (DUMP-FORMAT.md), so a window
can be older than the block that carries it — both ages are printed, labelled
apart, and every row's age is read from its own `capturedAt`, never `dumpedAt`
and never a clock.

No Blizzard API returns a repair bill for a character, and the KB has no per-
vendor repair flag; a static catalog cannot answer either. This reader answers
both from the `<given>-vendors.json` window a dump captures, committed once as
one real hand-extracted capture. No importer writes that file yet: automatic
ingest of the section for every dump, and the item_sources stock delta, are
separate increments. The changelog fragment says so.

The site ships this capability CLI-first (route is an em dash in
`wow-site/CAPABILITIES.md`): there is no visitor surface yet, so
`testing/capability_gate.py` holds the row to this script's `--self-test`, and
`testing/repair_cost_gate.py` consumes the `--json` output field by field.

Stdlib only; read-only over the state files; no clock in the logic.

Run:
  python3 wow-auction/router/scripts/repair_cost.py [--input F | --state-root D] [--npc NAME] [--json]
  python3 wow-auction/router/scripts/repair_cost.py --self-test
  python3 wow-auction/router/scripts/repair_cost.py --replay testing/fixtures/vendor-repair/expected.json
  python3 wow-auction/router/scripts/repair_cost.py --check-bindings
  python3 wow-auction/router/scripts/repair_cost.py --header
  python3 wow-auction/router/scripts/repair_cost.py --deopt

Exit 0 rows, 1 none (data present, no matching rows), 2 usage / named gap /
failed gate. An empty capture (no `vendors`) is a named gap, not "no rows
exist"; a filtered miss with `--npc` still exits 1. A gate that passes exits 0
even when the normal output is findings.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

SCHEMA = "wow-repair-cost/1"
AGE_FIELD = "capturedAt"

# The reads and writes of the answer. `npc_filter` is a request read: it MUST
# vary with --npc, or the tool answers every caller with one hardcoded window
# (the SkillCache failure). `input_files` is a source read: more captures means
# more rows. check_writes() fails when a row's fields drift from this table.
BINDINGS = {
    "reads": {
        "state_root": {"kind": "source", "varies": False,
                       "why": "the checkout resolves from its own location, not a second checkout"},
        "input_files": {"kind": "source", "varies": True,
                        "why": "each captured <given>-vendors.json is a set of vendor windows"},
        "npc_filter": {"kind": "request", "varies": True,
                       "why": "--npc narrows the answer to one merchant's windows"},
    },
    "writes": {
        "repair_rows": ["dataset", "npc", "canRepair", "repairCostCopper",
                        "repair_status", "itemCount", "observed_at",
                        "dumped_at", "age_field"],
    },
}

REPAIR_FIELDS = tuple(BINDINGS["writes"]["repair_rows"])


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
    """Every `<given>-vendors.json` under the state root, sorted by path.

    Deterministic order is stated here: primarily path string (which carries
    the character slug), never directory iteration order.
    """
    if not state_root.is_dir():
        return []
    return sorted((p for p in state_root.glob("*/*-vendors.json") if p.is_file()),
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
        raise ValueError(f"{path.name}: vendors capture is not a JSON object")
    return doc


def status_of(entry: dict) -> str:
    """An honest one-line verdict; a zero bill is never called free."""
    if not entry.get("canRepair"):
        return "cannot-repair"
    if "repairCostCopper" not in entry:
        return "no-bill-recorded"
    if int(entry.get("repairCostCopper") or 0) == 0:
        return "no-damage-at-capture"
    return "bill-due"


def repair_rows(section: dict, dataset: str, npc_filter) -> list[dict]:
    dumped = section.get("dumpedAt")
    rows = []
    for entry in section.get("vendors") or []:
        if not isinstance(entry, dict):
            continue
        npc = entry.get("npc")
        if npc_filter is not None and npc != npc_filter:
            continue
        has_bill = "repairCostCopper" in entry
        bill = int(entry["repairCostCopper"]) if has_bill else None
        rows.append({
            "dataset": dataset,
            "npc": npc,
            "canRepair": bool(entry.get("canRepair")),
            "repairCostCopper": bill,
            "repair_status": status_of(entry),
            "itemCount": int(entry.get("itemCount") or 0),
            "observed_at": entry.get("capturedAt"),
            "dumped_at": dumped,
            "age_field": AGE_FIELD,
        })
    # Repair-capable vendors first (that is where I can repair), then by the
    # cheapest bill, then vendor name, then dataset. Vendors that cannot repair
    # follow, by name. Stated here, never iteration order.
    rows.sort(key=lambda r: (not r["canRepair"],
                            r["repairCostCopper"] if r["repairCostCopper"] is not None else 0,
                            str(r["npc"]), r["dataset"]))
    return rows


def check_writes(rows: list[dict]) -> None:
    for row in rows:
        if tuple(row.keys()) != REPAIR_FIELDS:
            raise ValueError(f"repair row fields drifted from BINDINGS: {sorted(row)}")


def document(files: list[Path], npc_filter) -> dict:
    rows: list[dict] = []
    observed: list[int] = []
    dumped: list[int] = []
    for path in files:
        section = load_section(path)
        dataset = path.parent.name
        rows.extend(repair_rows(section, dataset, npc_filter))
        cap = section.get("dumpedAt")
        if isinstance(cap, (int, float)):
            dumped.append(int(cap))
        for entry in section.get("vendors") or []:
            if isinstance(entry, dict) and isinstance(entry.get("capturedAt"), (int, float)):
                observed.append(int(entry["capturedAt"]))
    rows.sort(key=lambda r: (not r["canRepair"],
                            r["repairCostCopper"] if r["repairCostCopper"] is not None else 0,
                            str(r["npc"]), r["dataset"], int(r["observed_at"] or 0)))
    check_writes(rows)
    newest = iso(max(observed)) if observed else "unrecorded"
    block = iso(max(dumped)) if dumped else "unrecorded"
    bills = [r["repairCostCopper"] for r in rows if r["repairCostCopper"]]
    header = {
        "source": ", ".join(rel(p) for p in files) if files else "no capture in state root",
        "build": SCHEMA,
        "generated_at": newest,
        "content_checked_at": newest,
        "dumped_at": block,
        "age_basis": "capturedAt per window (never dumpedAt, never a clock); dumped_at labelled apart",
        "counts": {
            "vendors": len(rows),
            "repairable": sum(1 for r in rows if r["canRepair"]),
            "bill_due": sum(1 for r in rows if r["repair_status"] == "bill-due"),
            "no_damage": sum(1 for r in rows if r["repair_status"] == "no-damage-at-capture"),
            "cannot_repair": sum(1 for r in rows if r["repair_status"] == "cannot-repair"),
            "no_bill": sum(1 for r in rows if r["repair_status"] == "no-bill-recorded"),
            "total_bill_copper": sum(bills),
        },
        "bindings": {
            "npc_filter": npc_filter,
            "input_files": [rel(p) for p in files],
        },
    }
    return {"header": header, "repair_rows": rows}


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
            "steps": ["resolve_files", "load_section", "repair_rows",
                      "check_writes", "header"],
            "ordering": {
                "repair_rows": "repair-capable first, then cheapest bill, then vendor name, then dataset, then observed_at",
            }}


# --- gates -------------------------------------------------------------------
def _synthetic_capture(path: Path, npc: str, bill, can_repair: bool = True) -> None:
    entry = {"npc": npc, "canRepair": can_repair, "itemCount": 7,
             "capturedAt": 1796232783}
    if bill is not None:
        entry["repairCostCopper"] = bill
    path.write_text(json.dumps({
        "source": "synthetic fixture, hand-constructed for the self-test",
        "dumpedAt": 1796232820,
        "vendors": [entry],
    }, indent=1) + "\n", encoding="utf-8")


def self_test() -> int:
    """Hermetic proof: constructs its own fixture, then corrupts it."""
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-vendors.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, "Krinkle Goodsteel", 1830)
        a = document([f1], None)
        b = document([f1], None)
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), \
            "two runs are not byte-identical"
        checks += 1
        rr = a["repair_rows"]
        assert len(rr) == 1 and rr[0]["npc"] == "Krinkle Goodsteel", "repair row lost"
        assert rr[0]["repairCostCopper"] == 1830 and rr[0]["repair_status"] == "bill-due", \
            "a real bill was not read"
        assert rr[0]["observed_at"] == 1796232783 and rr[0]["age_field"] == "capturedAt", \
            "age did not come from capturedAt"
        assert rr[0]["dumped_at"] == 1796232820, "the two ages were not labelled apart"
        checks += 4
        # A zero bill is "no damage at capture", never "free".
        _synthetic_capture(f1, "Gibbert", 0)
        z = document([f1], None)["repair_rows"][0]
        assert z["repair_status"] == "no-damage-at-capture" and z["repairCostCopper"] == 0, \
            "a zero bill was misread as free or lost"
        checks += 1
        # A vendor that cannot repair carries no invented bill.
        _synthetic_capture(f1, "Barim Jurgenstaad", None, can_repair=False)
        c = document([f1], None)["repair_rows"][0]
        assert c["repair_status"] == "cannot-repair" and c["repairCostCopper"] is None, \
            "an unrepairable vendor was given a bill"
        checks += 1
        # A request read must vary: --npc on a name no fixture carries empties rows.
        assert document([f1], "__no_such_vendor__")["repair_rows"] == [], \
            "npc_filter is hardcoded; every caller sees the same window"
        checks += 1
        # A source read must vary: a second capture adds rows.
        f2 = root / "elan-sleazebagano" / "elan-vendors.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, "Nixxrak", 10068)
        d = document([f1, f2], None)
        assert len(d["repair_rows"]) == 2, \
            "input_files is hardcoded; a second capture changed nothing"
        checks += 1
        # Planted defect: corrupt one bill. The reader must move, so a replay
        # built from these rows cannot pass over a wrong bill silently.
        corrupt = json.loads(f2.read_text(encoding="utf-8"))
        corrupt["vendors"][0]["repairCostCopper"] = 999999
        f2.write_text(json.dumps(corrupt, indent=1) + "\n", encoding="utf-8")
        e = document([f1, f2], None)["repair_rows"]
        assert any(r["repairCostCopper"] == 999999 for r in e), \
            "planted defect did not reach the answer (blinded reader)"
        checks += 1
        # Empty case refuses with a named gap, never "no rows exist".
        assert discover(root / "no-such-root") == [], "empty-state probe mis-shaped"
        checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(bill-corruption reached the answer)")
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
    by_npc = {(r["npc"], r["dataset"]): r for r in doc["repair_rows"]}
    for want in exp["expected_repair_rows"]:
        got = by_npc.get((want["npc"], want["dataset"]))
        if got != want:
            print(f"replay: repair row {want['npc']} differs:\n got {got}\nwant {want}",
                  file=sys.stderr)
            return 1
    n = len(exp["expected_repair_rows"]) + 1
    print(f"replay: PASS {n} hand-checked case(s) over {got_counts['vendors']} vendor(s)")
    return 0


def check_bindings() -> int:
    """Prove each `varies: True` read actually moves the row payloads."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-vendors.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, "Krinkle Goodsteel", 1830)
        base_row_payload = document([f1], None)["repair_rows"]
        # Row payloads only: the header echoes npc_filter, so comparing whole
        # documents would pass on a frozen filter for the wrong reason.
        sent_row_payload = document([f1], "__no_such_vendor__")["repair_rows"]
        assert base_row_payload != sent_row_payload, \
            "npc_filter (request) is bound to a constant"
        f2 = root / "elan-sleazebagano" / "elan-vendors.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, "Nixxrak", 10068)
        more_row_payload = document([f1, f2], None)["repair_rows"]
        assert base_row_payload != more_row_payload, \
            "input_files (source) is bound to a constant"
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def human(doc: dict) -> str:
    h = doc["header"]
    c = h["counts"]
    lines = [f"{SCHEMA}  source={h['source']}",
             f"observed {h['generated_at']} (age from {h['age_basis']}); "
             f"dumped_at {h['dumped_at']} (dumpedAt)",
             (f"{c['vendors']} vendor window(s): {c['repairable']} repair-capable, "
              f"{c['bill_due']} with a bill, {c['no_damage']} with no damage at capture, "
              f"{c['cannot_repair']} that cannot repair; "
              f"bills total {c['total_bill_copper']}c"),
             ""]
    for r in doc["repair_rows"]:
        bill = ("no bill" if r["repairCostCopper"] is None
                else f"{r['repairCostCopper']}c (`repairCostCopper`)")
        lines.append(f"{r['npc']}: {r['repair_status']}; bill {bill}; "
                     f"canRepair={r['canRepair']} (`canRepair`); "
                     f"itemCount={r['itemCount']} (`itemCount`); "
                     f"observed_at={r['observed_at']} ({r['age_field']}); "
                     f"dumped_at={r['dumped_at']} (dumpedAt) [{r['dataset']}]")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="repair_cost.py — repair bills and where to repair")
    ap.add_argument("--input", help="one <given>-vendors.json capture")
    ap.add_argument("--state-root", help="directory of <slug>/<given>-vendors.json (default: checkout wow-character/)")
    ap.add_argument("--npc", help="filter to one merchant NPC name")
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
            print("replay: no captured <given>-vendors.json in the state root", file=sys.stderr)
            return 2
        return replay(Path(args.replay).expanduser(), files)

    ctx = {"proven": [], "bindings_used": {"npc_filter": args.npc,
                                            "input_files": "resolved"}}
    try:
        files = step(ctx, "resolve_files", resolve_files, args)
        if not files:
            print("repair_cost: no captured <given>-vendors.json in the state root "
                  "(named gap: no vendors capture)", file=sys.stderr)
            return 2
        doc = step(ctx, "document", document, files, args.npc)
        if not doc["repair_rows"] and args.npc is None:
            print("repair_cost: empty vendors capture "
                  "(named gap: no vendors in the section)", file=sys.stderr)
            return 2
    except Exception as exc:  # noqa: BLE001
        print("repair_cost: deopt " + json.dumps(ctx.get("failed", {}), sort_keys=True)
              + f" — {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.header:
        print(json.dumps({"header": doc["header"]}, sort_keys=True))
        return 0
    if args.json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        print(human(doc))
    return 0 if doc["repair_rows"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
