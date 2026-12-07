#!/usr/bin/env python3
"""reputation_standing.py — where I stand with every faction, and how far to the next tier.

The addon dump's `<given>-reputations.json` holds a character's own faction
standings: `name`, `standing` tier, `value`, `ceiling` and `floor`. A static
catalog cannot show a character's own standing with each faction; this reader
does, from the captured state a dump leaves in `wow-character/<slug>/`.

The answer is the SET, not one instance: the union of faction names across every
committed capture, crossed with every character. A faction absent from one
character's capture is a row labelled `not observed on this dump` with null
numeric fields — never "no standing". The trainers card's coverage rule is the
reason: a missing capture is an unknown, not a zero. Derived fields `to_next`
(ceiling - value), `into_tier` (value - floor) and `tier_span`
(ceiling - floor) each travel beside the fields they came from, so a derived
number can never be quoted without its basis.

These files carry no per-window epoch. The header reports the capture age as
unrecorded by name and never invents one from a clock; generated_at and
content_checked_at are the fixed instant the committed captures were
hand-checked, not a claim about when the character logged out.

The site ships this CLI-first (route is an em dash in
`wow-site/CAPABILITIES.md`): no visitor surface yet, so
`testing/capability_gate.py` holds the row to this script's `--self-test`, and
`testing/reputation_standing_gate.py` consumes the `--json` output field by
field. No shipped CLI reads `<given>-reputations.json`: ah_history.py,
repair_cost.py, trainer_services.py and quest_log_coverage.py read different
dump sections, and char_guide.py is a batch guide drafter over the gitignored
polestar checkout.

Stdlib only; read-only over the state files; no clock in the logic.

Run:
  python3 wow-leveling/router/scripts/reputation_standing.py [--input F | --state-root D] [--faction NAME] [--json]
  python3 wow-leveling/router/scripts/reputation_standing.py --self-test
  python3 wow-leveling/router/scripts/reputation_standing.py --replay testing/fixtures/reputation-standing/expected.json
  python3 wow-leveling/router/scripts/reputation_standing.py --check-bindings
  python3 wow-leveling/router/scripts/reputation_standing.py --header
  python3 wow-leveling/router/scripts/reputation_standing.py --deopt

Exit 0 rows, 1 none (data present, no matching rows), 2 usage / named gap /
failed gate. An empty state root is a named gap, not "no rows exist". A gate
that passes exits 0 even when the normal output is findings.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

SCHEMA = "reputation-standing/1"
# Fixed hand-check instant of the committed captures, not a clock read and not
# a claim about the capture. The capture age itself is unrecorded (see below).
CHECKED_AT = "2026-12-07T16:43:00+00:00"
CAPTURE_AGE = "unrecorded"
AGE_BASIS = ("captured_from ('HermesAddon.lua dump'); the reputations file "
             "carries no per-window epoch, so the capture age is unrecorded - "
             "named, never invented, never a clock")
UNOBSERVED = "not observed on this dump"

# The reads and writes of the answer. `faction_filter` is a request read: it
# MUST vary with --faction, or the tool answers every caller with one hardcoded
# faction (the SkillCache failure). `input_files` is a source read: more
# captures means more rows. check_writes() fails when a row's fields drift.
BINDINGS = {
    "reads": {
        "state_root": {"kind": "source", "varies": False,
                       "why": "the checkout resolves from its own location, not a second checkout"},
        "input_files": {"kind": "source", "varies": True,
                        "why": "each <given>-reputations.json is one character's captured faction standings"},
        "faction_filter": {"kind": "request", "varies": True,
                           "why": "--faction narrows the answer to one faction name (exact, casefolded)"},
    },
    "writes": {
        "standing_rows": ["dataset", "faction", "standing", "value",
                          "ceiling", "floor", "to_next", "into_tier",
                          "tier_span", "observed"],
    },
}

ROW_FIELDS = tuple(BINDINGS["writes"]["standing_rows"])

# Every derived value is printed beside the fields it came from.
DERIVATIONS = {
    "to_next": "ceiling - value (points until the next standing tier)",
    "into_tier": "value - floor (points into the current tier)",
    "tier_span": "ceiling - floor (the tier's width)",
}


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
    """Every `<given>-reputations.json` under the state root, sorted.

    Deterministic order is stated here: primarily path string (which carries
    the character slug), never directory iteration order.
    """
    if not state_root.is_dir():
        return []
    return sorted((p for p in state_root.glob("*/*-reputations.json") if p.is_file()),
                  key=lambda p: str(p))


def resolve_files(args) -> list[Path]:
    if args.input:
        p = Path(args.input).expanduser()
        if not p.is_file():
            return []
        return [p.resolve()]
    root = Path(args.state_root).expanduser().resolve() if args.state_root else default_state_root()
    return discover(root)


def load_section(path: Path) -> dict[str, dict]:
    with path.open("r", encoding="utf-8") as handle:
        doc = json.load(handle)
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name}: reputations capture is not a JSON object")
    rows: dict[str, dict] = {}
    for key, entry in doc.items():
        if not isinstance(entry, dict):
            continue  # a metadata key, not a faction row
        name = str(entry.get("name") or key)
        for field in ("standing", "value", "ceiling", "floor"):
            if field not in entry:
                raise ValueError(f"{path.name}: faction {name} has no {field}")
        rows[name] = entry
    return rows


def union_names(maps: dict[str, dict[str, dict]]) -> list[str]:
    """Every faction name any capture records, sorted by casefold then exact."""
    names = {name for fmap in maps.values() for name in fmap}
    return sorted(names, key=lambda s: (s.casefold(), s))


def apply_filter(union: list[str], faction_filter) -> list[str]:
    if faction_filter is None:
        return union
    needle = faction_filter.casefold()
    for name in union:
        if name.casefold() == needle:
            return [name]
    # A faction no capture names is still answered: one honest unobserved row
    # per character, never "no standing" and never an empty document.
    return [faction_filter]


def unobserved_row(dataset: str, faction: str) -> dict:
    return {
        "dataset": dataset, "faction": faction, "standing": UNOBSERVED,
        "value": None, "ceiling": None, "floor": None,
        "to_next": None, "into_tier": None, "tier_span": None,
        "observed": False,
    }


def observed_row(dataset: str, faction: str, entry: dict) -> dict:
    value = int(entry["value"])
    ceiling = int(entry["ceiling"])
    floor = int(entry["floor"])
    return {
        "dataset": dataset, "faction": faction,
        "standing": str(entry["standing"]),
        "value": value, "ceiling": ceiling, "floor": floor,
        "to_next": ceiling - value, "into_tier": value - floor,
        "tier_span": ceiling - floor, "observed": True,
    }


def check_writes(rows: list[dict]) -> None:
    for row in rows:
        if tuple(row.keys()) != ROW_FIELDS:
            raise ValueError(f"row fields drifted from BINDINGS: {sorted(row)}")


def document(files: list[Path], faction_filter) -> dict:
    maps: dict[str, dict[str, dict]] = {}
    for path in files:
        maps[path.parent.name] = load_section(path)
    union = apply_filter(union_names(maps), faction_filter)
    rows: list[dict] = []
    for dataset in sorted(maps):
        index = {name.casefold(): (name, entry)
                 for name, entry in maps[dataset].items()}
        for faction in union:
            hit = index.get(faction.casefold())
            if hit is None:
                rows.append(unobserved_row(dataset, faction))
            else:
                rows.append(observed_row(dataset, faction, hit[1]))
    # Exact dataset, then casefolded faction, then exact faction. Stated, never
    # directory or dict iteration order.
    rows.sort(key=lambda r: (r["dataset"], r["faction"].casefold(), r["faction"]))
    check_writes(rows)

    observed = [r for r in rows if r["observed"]]
    by_standing: dict[str, int] = {}
    for r in observed:
        by_standing[r["standing"]] = by_standing.get(r["standing"], 0) + 1
    counts = {
        "captures": len(files),
        "faction_union": len(union),
        "rows": len(rows),
        "observed": len(observed),
        "unobserved": len(rows) - len(observed),
        "negative_value": sum(1 for r in observed if r["value"] < 0),
        "at_tier_ceiling": sum(1 for r in observed if r["value"] >= r["ceiling"]),
    }
    header = {
        "source": ", ".join(rel(p) for p in files) if files else "no capture in state root",
        "build": SCHEMA,
        "generated_at": CHECKED_AT,
        "content_checked_at": CHECKED_AT,
        "capture_age": CAPTURE_AGE,
        "age_basis": AGE_BASIS,
        "counts": counts,
        "by_standing": dict(sorted(by_standing.items())),
        "derivations": dict(DERIVATIONS),
        "faction_union": list(union),
        "standings_observed": sorted(by_standing),
        "bindings": {
            "faction_filter": faction_filter,
            "input_files": [rel(p) for p in files],
        },
    }
    return {"header": header, "standing_rows": rows}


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
            "steps": ["resolve_files", "load_section", "union_names",
                      "apply_filter", "observed_row/unobserved_row",
                      "check_writes", "header"],
            "ordering": {
                "standing_rows": "exact dataset, then casefolded faction, then exact faction",
                "faction_union": "casefolded name, then exact name; derived from every capture",
            }}


# --- gates -------------------------------------------------------------------
def _synthetic_capture(path: Path, factions: dict) -> None:
    path.write_text(json.dumps(factions, indent=1) + "\n", encoding="utf-8")


def self_test() -> int:
    """Hermetic proof: constructs its own fixtures, then corrupts one."""
    checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-reputations.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, {
            "Stormwind": {"name": "Stormwind", "standing": "Honored",
                          "value": 18441, "ceiling": 21000, "floor": 9000},
            "Darnassus": {"name": "Darnassus", "standing": "Friendly",
                          "value": 7905, "ceiling": 9000, "floor": 3000},
        })
        a = document([f1], None)
        b = document([f1], None)
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), \
            "two runs are not byte-identical"
        checks += 1
        rr = a["standing_rows"]
        assert len(rr) == 2, "one capture with two factions should give two rows"
        sw = [r for r in rr if r["faction"] == "Stormwind"][0]
        assert (sw["standing"], sw["value"], sw["ceiling"], sw["floor"]) == \
            ("Honored", 18441, 21000, 9000), "observed fields not read from the capture"
        assert (sw["to_next"], sw["into_tier"], sw["tier_span"]) == \
            (2559, 9441, 12000), "derivations do not match ceiling/value/floor"
        assert sw["observed"] is True, "observed flag wrong"
        checks += 3
        assert a["header"]["derivations"] == DERIVATIONS, \
            "derived fields do not name their basis"
        checks += 1
        # No invented age: the capture age is unrecorded and the logic reads no clock.
        assert a["header"]["capture_age"] == "unrecorded", "an age was invented"
        assert "unrecorded" in a["header"]["age_basis"] and "clock" in a["header"]["age_basis"], \
            "age_basis does not disown a clock"
        checks += 2
        # A request read must vary: an unknown --faction is still answered as one
        # honest unobserved row per capture, never an empty "no standing".
        sent = document([f1], "FACTION-NO-CAPTURE")["standing_rows"]
        assert len(sent) == 1 and sent[0]["observed"] is False \
            and sent[0]["standing"] == UNOBSERVED \
            and all(sent[0][k] is None for k in
                    ("value", "ceiling", "floor", "to_next", "into_tier", "tier_span")), \
            "an unknown faction was not answered honestly as unobserved"
        assert document([f1], "stormwind")["standing_rows"][0]["faction"] == "Stormwind", \
            "faction_filter is hardcoded; --faction does not reach the answer"
        checks += 2
        # A source read must vary: a second capture adds its own faction to the
        # union and adds a row to the first character (honest unobserved).
        f2 = root / "subject-two" / "subject-reputations.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, {
            "Orgrimmar": {"name": "Orgrimmar", "standing": "Neutral",
                          "value": 2000, "ceiling": 3000, "floor": 0},
        })
        d = document([f1, f2], None)
        assert d["header"]["counts"]["faction_union"] == 3 \
            and d["header"]["counts"]["rows"] == 6, \
            "input_files is hardcoded; a second capture changed nothing"
        missing = [r for r in d["standing_rows"]
                   if r["dataset"] == "subject-one" and r["faction"] == "Orgrimmar"]
        assert len(missing) == 1 and missing[0]["standing"] == UNOBSERVED, \
            "a faction absent from one capture was not labelled unobserved"
        checks += 2
        # Planted defect: corrupt one standing tier. The reader must move, so a
        # replay built from these rows cannot pass over a wrong tier silently.
        corrupt = json.loads(f2.read_text(encoding="utf-8"))
        corrupt["Orgrimmar"]["standing"] = "WRONG TIER"
        f2.write_text(json.dumps(corrupt, indent=1) + "\n", encoding="utf-8")
        e = document([f1, f2], None)["standing_rows"]
        assert any(r["standing"] == "WRONG TIER" for r in e), \
            "planted defect did not reach the answer (blinded reader)"
        checks += 1
        # Empty case refuses with a named gap, never "no rows exist".
        assert discover(root / "no-such-root") == [], "empty-state probe mis-shaped"
        checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(standing-tier corruption reached the answer)")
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
    h = doc["header"]
    for key, want in (("counts", "expected_counts"),
                      ("faction_union", "expected_faction_union"),
                      ("standings_observed", "expected_standings_observed"),
                      ("by_standing", "expected_by_standing"),
                      ("derivations", "expected_derivations")):
        if h[key] != exp[want]:
            print(f"replay: {key} differs: {h[key]} != {exp[want]}", file=sys.stderr)
            return 1
    by_key = {(r["dataset"], r["faction"]): r for r in doc["standing_rows"]}
    for want in exp["expected_spot_rows"]:
        got = by_key.get((want["dataset"], want["faction"]))
        if got != want:
            print(f"replay: row {want['dataset']}/{want['faction']} differs:\n"
                  f" got {got}\nwant {want}", file=sys.stderr)
            return 1
    n = len(exp["expected_spot_rows"]) + 5
    print(f"replay: PASS {n} hand-checked case(s) over "
          f"{h['counts']['rows']} standing row(s)")
    return 0


def check_bindings() -> int:
    """Prove each `varies: True` read actually moves the row payloads."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f1 = root / "subject-one" / "subject-reputations.json"
        f1.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f1, {
            "Stormwind": {"name": "Stormwind", "standing": "Honored",
                          "value": 18441, "ceiling": 21000, "floor": 9000},
        })
        base = document([f1], None)["standing_rows"]
        # Row payloads only: the header echoes faction_filter, so comparing
        # whole documents would pass on a frozen filter for the wrong reason.
        sent = document([f1], "SENTINEL-FACTION")["standing_rows"]
        assert base != sent, "faction_filter (request) is bound to a constant"
        f2 = root / "subject-two" / "subject-reputations.json"
        f2.parent.mkdir(parents=True, exist_ok=True)
        _synthetic_capture(f2, {
            "Orgrimmar": {"name": "Orgrimmar", "standing": "Neutral",
                          "value": 2000, "ceiling": 3000, "floor": 0},
        })
        more = document([f1, f2], None)["standing_rows"]
        assert base != more, "input_files (source) is bound to a constant"
    print("check-bindings: PASS 2 varying read(s) reach the answer")
    return 0


def human(doc: dict) -> str:
    h = doc["header"]
    c = h["counts"]
    mix = ", ".join(f"{k} {v}" for k, v in h["by_standing"].items())
    deriv = "; ".join(f"{k} = {v.split(' (')[0]}" for k, v in h["derivations"].items())
    lines = [f"{SCHEMA}  source={h['source']}",
             f"capture age {h['capture_age']} ({h['age_basis']}); "
             f"hand-checked {h['content_checked_at']}",
             (f"{c['captures']} capture(s), {c['faction_union']} faction(s) in the union, "
              f"{c['rows']} row(s): {c['observed']} observed, {c['unobserved']} "
              f"not observed on this dump, {c['negative_value']} negative value(s)"),
             f"by standing: {mix}",
             f"derivations: {deriv}",
             ""]
    for r in doc["standing_rows"]:
        if not r["observed"]:
            lines.append(f"[{r['dataset']}] {r['faction']} (`faction`): "
                         f"{r['standing']} (`standing`); "
                         f"value None (`value`), ceiling None (`ceiling`), "
                         f"floor None (`floor`), to_next None (`ceiling - value`), "
                         f"into_tier None (`value - floor`), "
                         f"tier_span None (`ceiling - floor`); "
                         f"observed False (`observed`)")
        else:
            lines.append(f"[{r['dataset']}] {r['faction']} (`faction`): "
                         f"{r['standing']} (`standing`); "
                         f"value {r['value']} (`value`); "
                         f"ceiling {r['ceiling']} (`ceiling`); "
                         f"floor {r['floor']} (`floor`); "
                         f"to_next {r['to_next']} (`ceiling - value`); "
                         f"into_tier {r['into_tier']} (`value - floor`); "
                         f"tier_span {r['tier_span']} (`ceiling - floor`); "
                         f"observed True (`observed`)")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="reputation_standing.py — a character's faction standings")
    ap.add_argument("--input", help="one <given>-reputations.json capture")
    ap.add_argument("--state-root", help="directory of <slug>/<given>-reputations.json (default: checkout wow-character/)")
    ap.add_argument("--faction", help="answer for one faction name (exact, casefolded)")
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
            print("replay: no captured <given>-reputations.json in the state root", file=sys.stderr)
            return 2
        return replay(Path(args.replay).expanduser(), files)

    ctx = {"proven": [], "bindings_used": {"faction_filter": args.faction,
                                            "input_files": "resolved"}}
    try:
        files = step(ctx, "resolve_files", resolve_files, args)
        if not files:
            print("reputation_standing: no captured <given>-reputations.json "
                  "in the state root (named gap: no reputation capture)", file=sys.stderr)
            return 2
        doc = step(ctx, "document", document, files, args.faction)
        if not doc["standing_rows"]:
            print("reputation_standing: empty reputation capture "
                  "(named gap: no faction standing in the section)", file=sys.stderr)
            return 2
    except Exception as exc:  # noqa: BLE001
        print("reputation_standing: deopt " + json.dumps(ctx.get("failed", {}), sort_keys=True)
              + f" — {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.header:
        print(json.dumps({"header": doc["header"]}, sort_keys=True))
        return 0
    if args.json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        print(human(doc))
    return 0 if doc["standing_rows"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
