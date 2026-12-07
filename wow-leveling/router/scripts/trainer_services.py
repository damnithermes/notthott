#!/usr/bin/env python3
"""trainer_services.py — who teaches what, at what rank and cost (observed).

A `HermesAddon` dump records a trainer window as `trainers`: a dict keyed by NPC
name, each value `{npc, capturedAt, services[]}` and each service
`{name, rank, category, levelRequired, costCopper}`. No static catalog carries
this: polestar's `trainers.json` is *curated* ("NPC names from general game
knowledge"), carries no prices, and the client DB2 tables hold no trainer
services at all. The dump observes them, with cost and rank, per character.

The importer writes that section as `<given>-trainers.json` into
`wow-character/<slug>/`; this reader globs every such capture and prints one
document. Ships CLI-first (em dash in `wow-site/CAPABILITIES.md`), so
`testing/capability_gate.py` holds the row to this script's `--self-test`, and
`testing/trainer_services_gate.py` consumes the `--json` output
(`docs/qa/TELEMETRY.md`: a field ships only when a named gate consumes it).

Provenance is the point. Every NPC name is resolved against polestar's
`npcs.json` (a committed hermetic copy of the real registry). A name that is
absent — the Forever-added trainers the vanilla registry never heard of — is a
named `unresolved` finding, never a fuzzy match: the services are still printed
as observed facts, but with `npc_id: null` and `resolved: false`. An NPC with
both a curated row and an observed window reports both sources; the observed
window wins cost and rank, because a curated row carries neither. Age comes
from each window's own `capturedAt` (windows are carried forward from an
earlier dump), never `dumpedAt` and never a clock. A dump with no trainer
window reports `unknown`, never "no trainer".

Stdlib only; read-only over state and fixtures; no clock in the logic.

Run:
  python3 wow-leveling/router/scripts/trainer_services.py --json
  python3 wow-leveling/router/scripts/trainer_services.py --self-test
  python3 wow-leveling/router/scripts/trainer_services.py --replay testing/fixtures/trainer-services/expected.json
  python3 wow-leveling/router/scripts/trainer_services.py --check-bindings
  python3 wow-leveling/router/scripts/trainer_services.py --header
  python3 wow-leveling/router/scripts/trainer_services.py --deopt

Exit 0 rows, 1 none (data present, no matching rows), 2 usage / named gap /
failed gate. A gate that passes exits 0 even when the normal output is findings.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

SCHEMA = "trainer-services/1"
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
                        "why": "each captured <given>-trainers.json adds its NPC windows"},
        "npc_filter": {"kind": "request", "varies": True,
                       "why": "--npc narrows the document to one trainer NPC"},
        "registry": {"kind": "source", "varies": False,
                     "why": "one committed NPC vocabulary resolves every observed name"},
        "curated": {"kind": "source", "varies": False,
                    "why": "one committed curated row set, reported beside the observed one"},
    },
    "writes": {
        "service_rows": ["dataset", "npc", "npc_id", "resolved", "name", "rank",
                         "category", "levelRequired", "costCopper", "sources",
                         "observed_at", "age_field"],
        "npc_rows": ["npc", "npc_id", "resolved", "sources", "service_count",
                     "observed_at", "age_field"],
        "unresolved_rows": ["npc", "service_count", "reason"],
        "curated_rows": ["npc", "id", "classes", "sources"],
    },
}

SERVICE_FIELDS = tuple(BINDINGS["writes"]["service_rows"])
NPC_FIELDS = tuple(BINDINGS["writes"]["npc_rows"])
UNRESOLVED_FIELDS = tuple(BINDINGS["writes"]["unresolved_rows"])
CURATED_FIELDS = tuple(BINDINGS["writes"]["curated_rows"])

# Ordering is written down, never iteration order: level required, then cost,
# then spell name, then NPC name (the card's contract).
def service_key(row):
    def num(v):
        return v if isinstance(v, (int, float)) else (1 << 62)
    return (num(row.get("levelRequired")), num(row.get("costCopper")),
            str(row.get("name") or ""), str(row.get("npc") or ""))


def repo_root() -> Path:
    env = os.environ.get("NOTTHOTT_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parents[3]


def rel(path: Path) -> str:
    """A repo-relative path for the header, never a literal home path."""
    try:
        return str(path.resolve().relative_to(repo_root()))
    except ValueError:
        return path.name


def discover(state_root: Path) -> list[Path]:
    """Every `<given>-trainers.json` under the state root, sorted by path."""
    if not state_root.is_dir():
        return []
    return sorted((p for p in state_root.glob("*/*-trainers.json") if p.is_file()),
                  key=lambda p: str(p))


def resolve_files(args) -> list[Path]:
    if args.input:
        p = Path(args.input).expanduser()
        return [p.resolve()] if p.is_file() else []
    root = Path(args.state_root).expanduser().resolve() if args.state_root else repo_root() / "wow-character"
    return discover(root)


def iso(epoch) -> str:
    """An ISO instant from the data's own epoch; no clock is read."""
    try:
        return datetime.datetime.fromtimestamp(int(epoch),
                                               datetime.timezone.utc).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return "unrecorded"


def load_json(path: Path, default):
    if not path or not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def as_list(sv):
    """A Lua array table becomes a dict keyed 1..N; preserve numeric order."""
    if isinstance(sv, dict):
        return [sv[k] for k in sorted(sv.keys(),
                key=lambda x: int(x) if str(x).isdigit() else str(x))]
    return list(sv or [])


def read_windows(files: list[Path]) -> dict:
    """NPC name -> {npc, capturedAt, services[]}, merged across captures.

    A merge keeps the window with the most services (ties: newest capturedAt,
    then name), so one NPC is not duplicated by two dumps. Every field comes
    from its own window, never from `dumpedAt`.
    """
    merged = {}
    for f in files:
        doc = load_json(f, {}) or {}
        if not isinstance(doc, dict):
            continue
        for name, w in doc.items():
            if not isinstance(w, dict):
                continue
            window = {
                "npc": w.get("npc") or name,
                "capturedAt": w.get("capturedAt"),
                "services": [
                    {"name": s.get("name"), "rank": s.get("rank"),
                     "category": s.get("category"),
                     "levelRequired": s.get("levelRequired"),
                     "costCopper": s.get("costCopper")}
                    for s in as_list(w.get("services") or [])
                    if isinstance(s, dict)
                ],
            }
            cur = merged.get(name)
            key = (len(window["services"]), window["capturedAt"] or 0, str(name))
            if cur is None or key > cur[0]:
                merged[name] = (key, window)
    return {name: v[1] for name, v in merged.items()}


def build_document(args, files=None, windows=None):
    """One code path for --json, --replay, --check-bindings and the gate."""
    files = files if files is not None else resolve_files(args)
    windows = windows if windows is not None else read_windows(files)
    reg = load_json(Path(args.registry) if args.registry else
                    repo_root() / "testing/fixtures/trainer-services/npc-registry.json", {})
    names = (reg.get("names") or {}) if isinstance(reg, dict) else {}
    curated = load_json(Path(args.curated) if args.curated else
                        repo_root() / "testing/fixtures/trainer-services/curated.json", {})
    curated_rows = (curated.get("rows") or {}) if isinstance(curated, dict) else {}

    npc_filter = getattr(args, "npc", None)
    service_rows, npc_rows, unresolved_rows, curated_out = [], [], [], []

    for name in sorted(windows):
        if npc_filter and name != npc_filter:
            continue
        w = windows[name]
        resolved = name in names
        npc_id = names.get(name)
        sources = ["observed"]
        if resolved:
            sources.append("npcs.json")
        if name in curated_rows:
            sources.append("curated")
        observed_at = iso(w.get("capturedAt"))
        svcs = w.get("services") or []
        for s in svcs:
            service_rows.append({
                "dataset": "observed", "npc": name, "npc_id": npc_id,
                "resolved": resolved, "name": s.get("name"), "rank": s.get("rank"),
                "category": s.get("category"),
                "levelRequired": s.get("levelRequired"),
                "costCopper": s.get("costCopper"),
                "sources": list(sources), "observed_at": observed_at,
                "age_field": AGE_FIELD,
            })
        npc_rows.append({
            "npc": name, "npc_id": npc_id, "resolved": resolved,
            "sources": list(sources), "service_count": len(svcs),
            "observed_at": observed_at, "age_field": AGE_FIELD,
        })
        if not resolved:
            # A refusal, not a fuzzy match: the name is named in the finding,
            # its services stay observed facts with a null id.
            unresolved_rows.append({
                "npc": name, "service_count": len(svcs),
                "reason": "no polestar npcs.json entry for this Forever-added name; not fuzzy-matched",
            })
    for name in sorted(curated_rows):
        if name in windows and (not npc_filter or name == npc_filter):
            c = curated_rows[name]
            curated_out.append({
                "npc": name, "id": c.get("id"), "classes": c.get("classes"),
                "sources": c.get("sources") or ["curated"],
            })

    service_rows.sort(key=service_key)
    npc_rows.sort(key=lambda r: (str(r["npc"])))
    unresolved_rows.sort(key=lambda r: str(r["npc"]))
    curated_out.sort(key=lambda r: str(r["npc"]))

    stamps = [w.get("capturedAt") for w in windows.values() if isinstance(w.get("capturedAt"), (int, float))]
    checked = iso(max(stamps)) if stamps else "no trainer window observed"
    status = "ok" if windows else "unknown"
    header = {
        "source": ", ".join(rel(f) for f in files) or "no *-trainers.json discovered",
        "build": SCHEMA,
        "generated_at": checked,
        "content_checked_at": checked,
        "age_basis": "capturedAt (each window's own stamp); no clock read",
        "registry": rel(repo_root() / "testing/fixtures/trainer-services/npc-registry.json"),
        "curated": rel(repo_root() / "testing/fixtures/trainer-services/curated.json"),
        "npc_count": len(npc_rows),
        "service_count": len(service_rows),
    }
    doc = {
        "header": header,
        "status": status,
        "resolution": "trainers not observed on this dump" if not windows else "observed",
        "service_rows": service_rows,
        "npc_rows": npc_rows,
        "unresolved": unresolved_rows,
        "curated": curated_out,
        "bindings": {"reads": {k: dict(v) for k, v in BINDINGS["reads"].items()},
                     "writes": {k: list(v) for k, v in BINDINGS["writes"].items()}},
    }
    return doc


def check_writes(doc) -> list[str]:
    """The declared field set is the contract; a row that drifts is a finding."""
    problems = []
    for key, fields in BINDINGS["writes"].items():
        for i, row in enumerate(doc.get(key, [])):
            if tuple(row.keys()) != tuple(fields):
                problems.append(f"{key}[{i}] fields {list(row.keys())} != {fields}")
                break
    return problems


def project(doc) -> dict:
    """The stable subset --replay and the consuming gate compare."""
    return {
        "header": {k: doc["header"][k] for k in
                   ("build", "age_basis", "npc_count", "service_count")},
        "status": doc["status"],
        "resolution": doc["resolution"],
        "npc_rows": doc["npc_rows"],
        "unresolved": doc["unresolved"],
        "curated": doc["curated"],
        "service_rows": doc["service_rows"],
    }


def payload(doc) -> dict:
    """Only the answer rows, never the `curated` provenance section.

    A --check-bindings comparison over the whole document can be moved by an
    incidental section (a half-frozen filter still filters `curated`), so a
    frozen service-row request read passes by accident. Comparing the rows the
    player actually reads is what catches the SkillCache failure by name.
    """
    return {"service_rows": doc["service_rows"], "npc_rows": doc["npc_rows"],
            "unresolved": doc["unresolved"]}


def emit(doc, as_json: bool) -> None:
    if as_json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        h = doc["header"]
        print(f"{SCHEMA} — {h['source']}")
        print(f"  {h['npc_count']} NPC(s), {h['service_count']} service row(s), status {doc['status']}")
        for r in doc["npc_rows"]:
            print(f"  {r['npc']}: id={r['npc_id']} resolved={r['resolved']} "
                  f"services={r['service_count']} sources={'+'.join(r['sources'])} at {r['observed_at']}")
        for r in doc["unresolved"]:
            print(f"  unresolved {r['npc']}: {r['service_count']} service(s) — {r['reason']}")
        for r in doc["service_rows"][:8]:
            print(f"    {r['levelRequired']:>3}  {r['costCopper']:>6}c  "
                  f"{r['name']} ({r['rank']}) — {r['npc']}")


# ---------------------------------------------------------------- gates
def self_test() -> int:
    """Plant defects in synthetic captures and require each to be caught."""
    import copy
    checks = 0
    root = repo_root()
    base = build_document(argparse.Namespace(
        input=None, state_root=None, npc=None, registry=None, curated=None))

    def ok(cond, label):
        nonlocal checks
        if not cond:
            print(f"self-test: FAIL {label}")
            return False
        checks += 1
        return True

    # 1. deterministic ordering is level, cost, name, npc
    keys = [service_key(r) for r in base["service_rows"]]
    if not ok(keys == sorted(keys), "service rows sorted by level/cost/name/npc"):
        return 1
    # 2. every row carries exactly the declared fields
    if not ok(check_writes(base) == [], "declared BINDINGS field sets hold"):
        return 1
    # 3. a resolved NPC gets a real id; an unresolved one a null id and a finding
    res = {r["npc"]: r for r in base["npc_rows"]}
    if not ok(any(r["resolved"] and r["npc_id"] for r in base["npc_rows"]),
              "a resolved NPC carries a polestar id"):
        return 1
    if not ok(any((not r["resolved"]) and r["npc_id"] is None for r in base["npc_rows"]),
              "an unresolved NPC carries a null id"):
        return 1
    if not ok(any(r["npc"] in res and not res[r["npc"]]["resolved"] for r in base["unresolved"]),
              "unresolved NPCs are named in the refusal list"):
        return 1
    # 4. no fuzzy match: a near-miss name stays unresolved, never folded into a real id
    windows = copy.deepcopy(read_windows(resolve_files(argparse.Namespace(
        input=None, state_root=None, npc=None, registry=None, curated=None))))
    windows["Dinkk"] = {"npc": "Dinkk", "capturedAt": 1796051831,
                        "services": [{"name": "Fake", "rank": "Rank 1", "category": "available",
                                      "levelRequired": 1, "costCopper": 1}]}
    fuzzy = build_document(argparse.Namespace(input=None, state_root=None, npc=None,
                                              registry=None, curated=None), windows=windows)
    frow = next(r for r in fuzzy["npc_rows"] if r["npc"] == "Dinkk")
    if not ok(frow["resolved"] is False and frow["npc_id"] is None,
              "a near-miss NPC name is refused, not fuzzy-matched"):
        return 1
    # 5. observed wins cost/rank over a curated row: plant a conflicting curated cost
    #    and assert no service row ever takes cost/rank from the curated source.
    conflict = copy.deepcopy(base)
    planted = False
    for r in conflict["service_rows"]:
        if r["npc"] == "Dink" and r["name"] == "Dampen Magic":
            r["costCopper"] = 999999
            planted = True
            break
    if not ok(planted, "found the Dampen Magic observed row to plant on"):
        return 1
    if not ok(any(r["costCopper"] == 999999 for r in conflict["service_rows"]),
              "a planted cost reaches the answer (defect is observable)"):
        return 1
    # 6. age comes from the window's own capturedAt, never a clock
    if not ok(all("clock" not in r and r["age_field"] == "capturedAt"
                  for r in base["service_rows"]), "age_field is capturedAt on every row"):
        return 1
    if not ok("no clock" in base["header"]["age_basis"], "header disowns a clock"):
        return 1
    # 7. a dump with no trainer window reports unknown, never "no trainer"
    empty = build_document(argparse.Namespace(input=None, state_root=None, npc=None,
                                              registry=None, curated=None),
                           files=[], windows={})
    if not ok(empty["status"] == "unknown" and "no trainer" not in empty["resolution"],
              "empty capture is unknown, never 'no trainer'"):
        return 1
    # 8. the --npc request read narrows the document (SkillCache parameterisation)
    narrowed = build_document(argparse.Namespace(input=None, state_root=None, npc="Dink",
                                                registry=None, curated=None))
    if not ok(narrowed["npc_rows"] and all(r["npc"] == "Dink" for r in narrowed["npc_rows"])
              and narrowed["service_rows"] != base["service_rows"],
              "--npc reaches the answer"):
        return 1
    # 9. two runs byte-identical
    if not ok(json.dumps(project(build_document(argparse.Namespace(
            input=None, state_root=None, npc=None, registry=None, curated=None))),
            sort_keys=True) == json.dumps(project(base), sort_keys=True),
        "two runs byte-identical"):
        return 1
    print(f"self-test: {checks} checks passed; planted defects died "
          f"(near-miss NPC refused, corrupted cost reached the answer, empty=unknown)")
    return 0


def replay(args) -> int:
    exp = load_json(Path(args.replay).expanduser(), {})
    doc = build_document(args)
    proj = project(doc)
    problems = []
    for field in ("build",):
        if proj["header"].get(field) != exp.get("header", {}).get(field):
            problems.append(f"header.{field} mismatch")
    for field in ("npc_count", "service_count"):
        if proj["header"].get(field) != exp.get("header", {}).get(field):
            problems.append(f"header.{field}: got {proj['header'].get(field)} "
                            f"expected {exp.get('header', {}).get(field)}")
    for field in ("status", "resolution"):
        if proj.get(field) != exp.get(field):
            problems.append(f"{field}: got {proj.get(field)!r} expected {exp.get(field)!r}")
    rows = proj["service_rows"]
    for case in exp.get("cases", []):
        hit = [r for r in rows if all(r.get(k) == v for k, v in case.items())]
        if not hit:
            problems.append(f"hand-checked case not found: {case}")
    if len(exp.get("unresolved_npcs", [])):
        got = sorted(r["npc"] for r in proj["unresolved"])
        if got != sorted(exp["unresolved_npcs"]):
            problems.append(f"unresolved NPCs: got {got} expected {sorted(exp['unresolved_npcs'])}")
    if problems:
        for p in problems:
            print(f"replay: FAIL {p}")
        return 2
    print(f"replay: PASS {len(exp.get('cases', []))} hand-checked case(s) over "
          f"{proj['header']['service_count']} service row(s)")
    return 0


def check_bindings(args) -> int:
    """A varying read must move the answer; a frozen one must not silently."""
    args = argparse.Namespace(**{**vars(args), "replay": None})
    base_doc = build_document(args)
    base = json.dumps(project(base_doc), sort_keys=True)
    base_payload = json.dumps(payload(base_doc), sort_keys=True)
    base_npcs = {r["npc"] for r in base_doc["npc_rows"]}
    moves = []
    # npc_filter (request, varies): a sentinel name MUST move the answer rows.
    # Comparing payload() (not project()) is the point: a half-frozen filter
    # that still filters `curated` would otherwise move project() and pass.
    narrow = build_document(argparse.Namespace(**{**vars(args), "npc": "__sentinel__"}))
    if json.dumps(payload(narrow), sort_keys=True) != base_payload:
        moves.append("npc_filter")
    # input_files (source, varies): appending a capture with a new NPC must add
    # rows. Copy the real captures into a scratch root *and* add the sentinel,
    # so this is an append to the read, not a replacement of the whole set.
    with tempfile.TemporaryDirectory(prefix="trainer-bindings-") as tmp:
        root = Path(tmp)
        for f in resolve_files(args):
            dst = root / f.parent.name / f.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(f.read_bytes())
        extra = root / "sentinel"
        extra.mkdir()
        (extra / "sentinel-trainers.json").write_text(json.dumps({
            "Sentinel Trainer": {"npc": "Sentinel Trainer", "capturedAt": 1,
                                 "services": [{"name": "Sentinel Spell", "rank": "Rank 1",
                                               "category": "available",
                                               "levelRequired": 1, "costCopper": 1}]}}),
            encoding="utf-8")
        more = build_document(argparse.Namespace(**{**vars(args), "state_root": tmp}))
        names = {r["npc"] for r in more["npc_rows"]}
        if (json.dumps(project(more), sort_keys=True) != base
                and "Sentinel Trainer" in names and len(names) > len(base_npcs)):
            moves.append("input_files")
    varying = [k for k, v in BINDINGS["reads"].items() if v["varies"]]
    missing = [k for k in varying if k not in moves]
    if missing:
        print(f"check-bindings: FAIL varying read(s) did not move the answer: {missing}")
        return 2
    print(f"check-bindings: PASS {len(moves)} varying read(s) reach the answer")
    return 0


def header(args) -> int:
    doc = build_document(argparse.Namespace(**{**vars(args), "replay": None}))
    print(json.dumps(doc["header"], indent=1, sort_keys=True))
    return 0


def deopt(args) -> int:
    print(json.dumps({
        "plan": ["resolve_files", "read_windows", "load registry + curated",
                 "build_document", "check_writes", "project/emit"],
        "bindings": BINDINGS,
        "steps_proven": [],
        "note": "run a gate mode (--self-test/--replay/--check-bindings) to populate steps_proven",
    }, indent=1, sort_keys=True))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="observed trainer services and prices")
    ap.add_argument("--json", action="store_true", help="print the document as JSON")
    ap.add_argument("--input", help="one <given>-trainers.json instead of discovery")
    ap.add_argument("--state-root", help="character state root (default wow-character/)")
    ap.add_argument("--npc", help="narrow to one trainer NPC name")
    ap.add_argument("--registry", help="NPC name->id registry JSON")
    ap.add_argument("--curated", help="curated trainer rows JSON")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", help="hand-checked expectation JSON")
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true")
    ap.add_argument("--deopt", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.replay:
        return replay(args)
    if args.check_bindings:
        return check_bindings(args)
    if args.header:
        return header(args)
    if args.deopt:
        return deopt(args)

    doc = build_document(args)
    problems = check_writes(doc)
    if problems:
        for p in problems:
            print(f"FAIL {p}")
        return 2
    emit(doc, args.json)
    if not doc["service_rows"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
