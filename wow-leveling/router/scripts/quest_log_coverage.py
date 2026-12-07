#!/usr/bin/env python3
"""quest_log_coverage.py — the quests I'm holding, and the ids no page can name.

The addon dump's `<given>-completed-quests.json` persists the OPEN quest log as
`log`: every quest the character is holding right now, each with its id, name,
level, zone, complete flag and objective progress (have/need), beside the
`completed_count`, `resolved` and `unresolved_ids` the read model could not
name. A static catalog cannot show a character's own on-hand quests. The
capability-bindings pitfall names the failure this reader prevents: a planner
fed only a done-set drops every quest the character holds, and a skip line that
COUNTS unresolved rows without NAMING them is unauditable. So unresolved ids
are printed as rows by id, never a skip count.

This file carries no per-window epoch. `captured_from` names the dump the state
came from, but there is no observation instant to age — the reader reports the
capture age as unrecorded by name and never invents one from a clock. The
header's generated_at/content_checked_at are the fixed instant the committed
fixture was hand-checked, not a claim about when the character logged out.

The site ships this capability CLI-first (route is an em dash in
`wow-site/CAPABILITIES.md`): no visitor surface yet, so
`testing/capability_gate.py` holds the row to this script's `--self-test`, and
`testing/quest_log_coverage_gate.py` consumes the `--json` output field by
field. No shipped CLI reads `<given>-completed-quests.json`: ah_history.py,
repair_cost.py and trainer_services.py read different sections, and
char_guide.py is a batch guide drafter over the gitignored polestar checkout.

Stdlib only; read-only over the state files; no clock in the logic.

Run:
  python3 wow-leveling/router/scripts/quest_log_coverage.py [--input F | --state-root D] [--quest ID] [--json]
  python3 wow-leveling/router/scripts/quest_log_coverage.py --self-test
  python3 wow-leveling/router/scripts/quest_log_coverage.py --replay testing/fixtures/quest-log-coverage/expected.json
  python3 wow-leveling/router/scripts/quest_log_coverage.py --check-bindings
  python3 wow-leveling/router/scripts/quest_log_coverage.py --header
  python3 wow-leveling/router/scripts/quest_log_coverage.py --deopt

Exit 0 rows, 1 none (data present, no matching rows), 2 usage / named gap /
failed gate. An empty capture (no `log`) is a named gap, not "no rows exist";
a filtered miss with `--quest` still exits 1. A gate that passes exits 0 even
when the normal output is findings.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

SCHEMA = "quest-log-coverage/1"
# Fixed hand-check instant of the committed fixture, not a clock read and not a
# claim about the capture. The capture age itself is unrecorded (see below).
CHECKED_AT = "2026-12-07T15:13:00+00:00"
CAPTURE_AGE = "unrecorded"
AGE_BASIS = ("captured_from ('HermesAddon.lua dump'); the quest-log file carries "
             "no per-window epoch, so the capture age is unrecorded - named, "
             "never invented, never a clock")
UNRESOLVED_REASON = "not resolved to a quest in this build"

# The reads and writes of the answer. `quest_filter` is a request read: it MUST
# vary with --quest, or the tool answers every caller with one hardcoded log
# (the SkillCache failure). `input_files` is a source read: more captures means
# more rows. check_writes() fails when a row's fields drift from this table.
BINDINGS = {
    "reads": {
        "state_root": {"kind": "source", "varies": False,
                       "why": "the checkout resolves from its own location, not a second checkout"},
        "input_files": {"kind": "source", "varies": True,
                        "why": "each <given>-completed-quests.json is one character's captured quest log"},
        "quest_filter": {"kind": "request", "varies": True,
                         "why": "--quest narrows the on-hand log to one quest id"},
    },
    "writes": {
        "on_hand_rows": ["dataset", "id", "name", "level", "zone", "complete",
                         "objective_count", "objectives_done",
                         "objective_progress", "captured_from"],
        "unresolved_rows": ["dataset", "id", "reason"],
    },
}

ON_HAND_FIELDS = tuple(BINDINGS["writes"]["on_hand_rows"])
UNRESOLVED_FIELDS = tuple(BINDINGS["writes"]["unresolved_rows"])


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
    """Every `<given>-completed-quests.json` under the state root, sorted.

    Deterministic order is stated here: primarily path string (which carries
    the character slug), never directory iteration order.
    """
    if not state_root.is_dir():
        return []
    return sorted((p for p in state_root.glob("*/*-completed-quests.json") if p.is_file()),
                  key=lambda p: str(p))


def resolve_files(args) -> list[Path]:
    if args.input:
        p = Path(args.input).expanduser()
        if not p.is_file():
            return []
        return [p.resolve()]
    root = Path(args.state_root).expanduser().resolve() if args.state_root else default_state_root()
    return discover(root)


def load_section(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        doc = json.load(handle)
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name}: quest-log capture is not a JSON object")
    return doc


def objective_progress(entry: dict) -> str:
    """`have/need` per objective, sorted so the string cannot depend on order.

    A single objective reads `0/1`; four identical ones read
    `0/1,0/1,0/1,0/1`. Sorting is stated, never iteration order.
    """
    parts = sorted(f"{int(o.get('have') or 0)}/{int(o.get('need') or 0)}"
                   for o in (entry.get("objectives") or [])
                   if isinstance(o, dict))
    return ",".join(parts)


def on_hand_rows(section: dict, dataset: str, quest_filter) -> list[dict]:
    captured_from = section.get("captured_from")
    rows = []
    for entry in section.get("log") or []:
        if not isinstance(entry, dict):
            continue
        qid = entry.get("id")
        if quest_filter is not None and qid != quest_filter:
            continue
        objectives = [o for o in (entry.get("objectives") or []) if isinstance(o, dict)]
        rows.append({
            "dataset": dataset,
            "id": qid,
            "name": entry.get("name"),
            "level": entry.get("level"),
            "zone": entry.get("zone"),
            "complete": bool(entry.get("complete")),
            "objective_count": len(objectives),
            "objectives_done": sum(1 for o in objectives if o.get("done")),
            "objective_progress": objective_progress(entry),
            "captured_from": captured_from,
        })
    # On-hand quests by exact id, then dataset. Stated, never iteration order.
    rows.sort(key=lambda r: (int(r["id"]) if isinstance(r["id"], int) else 0,
                             r["dataset"]))
    return rows


def unresolved_rows(section: dict, dataset: str) -> list[dict]:
    """Unresolved ids are NAMED as rows, never collapsed into a skip count."""
    rows = []
    for uid in sorted(section.get("unresolved_ids") or []):
        rows.append({"dataset": dataset, "id": uid, "reason": UNRESOLVED_REASON})
    rows.sort(key=lambda r: (int(r["id"]) if isinstance(r["id"], int) else 0,
                             r["dataset"]))
    return rows


def check_writes(rows: list[dict], expected: tuple) -> None:
    for row in rows:
        if tuple(row.keys()) != expected:
            raise ValueError(f"row fields drifted from BINDINGS: {sorted(row)}")


def document(files: list[Path], quest_filter) -> dict:
    on_hand: list[dict] = []
    unresolved: list[dict] = []
    completed = resolved = ignored = dropped = 0
    for path in files:
        section = load_section(path)
        dataset = path.parent.name
        rows = on_hand_rows(section, dataset, quest_filter)
        on_hand.extend(rows)
        unresolved.extend(unresolved_rows(section, dataset))
        completed += int(section.get("completed_count") or 0)
        resolved += int(section.get("resolved") or 0)
        ignored += int(section.get("ignored_values") or 0)
        dropped += int(section.get("log_dropped") or 0)
    on_hand.sort(key=lambda r: (int(r["id"]) if isinstance(r["id"], int) else 0,
                                r["dataset"], int(r["objective_count"])))
    unresolved.sort(key=lambda r: (int(r["id"]) if isinstance(r["id"], int) else 0,
                                   r["dataset"]))
    check_writes(on_hand, ON_HAND_FIELDS)
    check_writes(unresolved, UNRESOLVED_FIELDS)
    header = {
        "source": ", ".join(rel(p) for p in files) if files else "no capture in state root",
        "build": SCHEMA,
        "generated_at": CHECKED_AT,
        "content_checked_at": CHECKED_AT,
        "capture_age": CAPTURE_AGE,
        "age_basis": AGE_BASIS,
        "counts": {
            "on_hand": len(on_hand),
            "completed": completed,
            "resolved": resolved,
            "unresolved": len(unresolved),
            "ignored_values": ignored,
            "log_dropped": dropped,
            "complete": sum(1 for r in on_hand if r["complete"]),
            "incomplete": sum(1 for r in on_hand if not r["complete"]),
            "with_objectives": sum(1 for r in on_hand if r["objective_count"] > 0),
            "total_objectives": sum(r["objective_count"] for r in on_hand),
        },
        "bindings": {
            "quest_filter": quest_filter,
            "input_files": [rel(p) for p in files],
        },
        # The set of ids the read model cannot name, sorted and deduplicated.
        # Occurrences per character remain the rows above, so a duplicate is
        # still named by dataset rather than collapsed into a skip count.
        "unresolved_ids": sorted({r["id"] for r in unresolved}),
    }
    return {"header": header, "on_hand_rows": on_hand, "unresolved_rows": unresolved}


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
            "steps": ["resolve_files", "load_section", "on_hand_rows",
                      "unresolved_rows", "check_writes", "header"],
            "ordering": {
                "on_hand_rows": "exact quest id, then dataset, then objective_count",
                "unresolved_rows": "exact id, then dataset; named, never a count",
            }}


# --- gates -------------------------------------------------------------------
def _synthetic_capture(path: Path, qid: int, name: str, *, unresolved=(98289,)) -> None:
    path.write_text(json.dumps({
        "character": "Subject-1",
        "captured_from": "synthetic fixture, hand-constructed for the self-test",
        "completed_count": 7,
        "resolved": 6,
        "ignored_values": 0,
        "log_dropped": 0,
        "unresolved_ids": list(unresolved),
        "quests": [],
        "log": [
            {"id": qid, "name": name, "level": 52, "zone": "Searing Gorge",
             "complete": False,
             "objectives": [{"text": "0/1 Mysterious Artifact", "done": False,
                             "have": 0, "need": 1}]},
        ],
    }, indent=1) + "\n", encoding="utf-8")


def self_test() -> int:
    """Hermetic proof: constructs its own fixture, then corrupts it."""
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-completed-quests.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, 3372, "Release Them")
        a = document([f1], None)
        b = document([f1], None)
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), \
            "two runs are not byte-identical"
        checks += 1
        rr = a["on_hand_rows"]
        assert len(rr) == 1 and rr[0]["id"] == 3372 and rr[0]["name"] == "Release Them", \
            "on-hand quest lost"
        assert rr[0]["objective_progress"] == "0/1" and rr[0]["objective_count"] == 1, \
            "objective progress not read from have/need"
        assert rr[0]["captured_from"].startswith("synthetic"), \
            "captured_from not carried onto the row"
        checks += 3
        # The unresolved id is NAMED as a row, never a skip count.
        ur = a["unresolved_rows"]
        assert len(ur) == 1 and ur[0]["id"] == 98289 and ur[0]["reason"] == UNRESOLVED_REASON, \
            "unresolved id was not named as a row"
        assert a["header"]["unresolved_ids"] == [98289], \
            "header did not name the unresolved id"
        checks += 2
        # No invented age: the capture age is unrecorded and the logic reads no clock.
        assert a["header"]["capture_age"] == "unrecorded", "an age was invented"
        assert "unrecorded" in a["header"]["age_basis"] and "clock" in a["header"]["age_basis"], \
            "age_basis does not disown a clock"
        checks += 2
        # A request read must vary: --quest on an id no fixture carries empties rows.
        assert document([f1], 99999999)["on_hand_rows"] == [], \
            "quest_filter is hardcoded; every caller sees the same log"
        checks += 1
        # A source read must vary: a second capture adds rows.
        f2 = root / "subject-two" / "subject-completed-quests.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, 3449, "Arcane Runes", unresolved=(99582,))
        d = document([f1, f2], None)
        assert len(d["on_hand_rows"]) == 2 and len(d["unresolved_rows"]) == 2, \
            "input_files is hardcoded; a second capture changed nothing"
        checks += 1
        # Planted defect: corrupt one quest name. The reader must move, so a
        # replay built from these rows cannot pass over a wrong name silently.
        corrupt = json.loads(f2.read_text(encoding="utf-8"))
        corrupt["log"][0]["name"] = "WRONG NAME"
        f2.write_text(json.dumps(corrupt, indent=1) + "\n", encoding="utf-8")
        e = document([f1, f2], None)["on_hand_rows"]
        assert any(r["name"] == "WRONG NAME" for r in e), \
            "planted defect did not reach the answer (blinded reader)"
        checks += 1
        # Empty case refuses with a named gap, never "no rows exist".
        assert discover(root / "no-such-root") == [], "empty-state probe mis-shaped"
        checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(quest-name corruption reached the answer)")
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
    if doc["header"]["unresolved_ids"] != exp["expected_unresolved_ids"]:
        print("replay: unresolved ids differ", file=sys.stderr)
        return 1
    by_key = {(r["id"], r["dataset"]): r for r in doc["on_hand_rows"]}
    for want in exp["expected_on_hand_rows"]:
        got = by_key.get((want["id"], want["dataset"]))
        if got != want:
            print(f"replay: on-hand row {want['id']} differs:\n got {got}\nwant {want}",
                  file=sys.stderr)
            return 1
    n = len(exp["expected_on_hand_rows"]) + len(exp["expected_unresolved_ids"]) + 1
    print(f"replay: PASS {n} hand-checked case(s) over {got_counts['on_hand']} "
          f"on-hand quest(s)")
    return 0


def check_bindings() -> int:
    """Prove each `varies: True` read actually moves the row payloads."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-completed-quests.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, 3372, "Release Them")
        base = document([f1], None)["on_hand_rows"]
        # Row payloads only: the header echoes quest_filter, so comparing whole
        # documents would pass on a frozen filter for the wrong reason.
        sent = document([f1], 99999999)["on_hand_rows"]
        assert base != sent, "quest_filter (request) is bound to a constant"
        f2 = root / "subject-two" / "subject-completed-quests.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, 3449, "Arcane Runes", unresolved=(99582,))
        more = document([f1, f2], None)["on_hand_rows"]
        assert base != more, "input_files (source) is bound to a constant"
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def human(doc: dict) -> str:
    h = doc["header"]
    c = h["counts"]
    lines = [f"{SCHEMA}  source={h['source']}",
             f"capture age {h['capture_age']} ({h['age_basis']}); "
             f"hand-checked {h['content_checked_at']}",
             (f"{c['on_hand']} on-hand quest(s): {c['complete']} complete, "
              f"{c['incomplete']} incomplete, {c['total_objectives']} objective(s); "
              f"{c['completed']} completed, {c['resolved']} resolved, "
              f"{c['unresolved']} unresolved id(s) named below"),
             ""]
    for r in doc["on_hand_rows"]:
        lines.append(f"quest {r['id']} (`id`): {r['name']} (`name`); "
                     f"level {r['level']} (`level`); zone {r['zone']} (`zone`); "
                     f"complete={r['complete']} (`complete`); "
                     f"objectives {r['objective_count']} (`objective_count`), "
                     f"done {r['objectives_done']} (`objectives_done`), "
                     f"progress {r['objective_progress']} (`objective_progress`); "
                     f"captured_from {r['captured_from']} (`captured_from`) "
                     f"[{r['dataset']}]")
    lines.append("")
    for r in doc["unresolved_rows"]:
        lines.append(f"unresolved quest id {r['id']} (`id`): {r['reason']} "
                     f"[{r['dataset']}]")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="quest_log_coverage.py — the on-hand quest log")
    ap.add_argument("--input", help="one <given>-completed-quests.json capture")
    ap.add_argument("--state-root", help="directory of <slug>/<given>-completed-quests.json (default: checkout wow-character/)")
    ap.add_argument("--quest", type=int, help="filter to one on-hand quest id")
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
            print("replay: no captured <given>-completed-quests.json in the state root", file=sys.stderr)
            return 2
        return replay(Path(args.replay).expanduser(), files)

    ctx = {"proven": [], "bindings_used": {"quest_filter": args.quest,
                                            "input_files": "resolved"}}
    try:
        files = step(ctx, "resolve_files", resolve_files, args)
        if not files:
            print("quest_log_coverage: no captured <given>-completed-quests.json "
                  "in the state root (named gap: no quest-log capture)", file=sys.stderr)
            return 2
        doc = step(ctx, "document", document, files, args.quest)
        if not doc["on_hand_rows"] and args.quest is None:
            print("quest_log_coverage: empty quest-log capture "
                  "(named gap: no on-hand log in the section)", file=sys.stderr)
            return 2
    except Exception as exc:  # noqa: BLE001
        print("quest_log_coverage: deopt " + json.dumps(ctx.get("failed", {}), sort_keys=True)
              + f" — {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.header:
        print(json.dumps({"header": doc["header"]}, sort_keys=True))
        return 0
    if args.json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        print(human(doc))
    return 0 if doc["on_hand_rows"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
