#!/usr/bin/env python3
"""quest_endpoints.py — where a quest is actually accepted and handed in.

A quest's ``zone`` field is where it is *granted*, not where it ends. Quest 3371
"Dwarven Justice" is granted in Ironforge and handed in to the Dying
Archaeologist in Searing Gorge, and trusting ``zone`` sends the player to the
wrong zone. Turn-in location comes from ``end.npc`` → that NPC's spawn zones.

Usage:
  python3 quest_endpoints.py --ids 3371,4726        # explicit quests
  python3 quest_endpoints.py --from-state douglas-falcon   # completed ids
  python3 quest_endpoints.py --self-test            # data-contract canaries
  python3 quest_endpoints.py --ids 3371 --json

Exit 0 on success, 1 when a requested quest cannot be resolved, 2 on a failed
self-test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parents[3])
DATA_CANDIDATES = (
    Path(os.environ.get("WOW_FOREVER_POLESTAR_DATA", "")) if os.environ.get("WOW_FOREVER_POLESTAR_DATA") else None,
    ROOT / "vendor/polestar/data/forever",
    ROOT / "wow-leveling/router/polestar/polestar/data/forever",
    ROOT / "wow-sync/databases/polestar/data/forever",
)


CANARY_PACK = ROOT / "testing/fixtures/quest-pack-canary"


def data_dir(override: str | None = None) -> Path:
    """The data pack to read.

    ``--data`` wins, then the committed canary slice, then a vendored pack.
    The canary slice is committed precisely so the gate runs on a clone with no
    vendor tree; the full pack is only needed for real lookups.
    """
    candidates = ([Path(override)] if override else []) + list(DATA_CANDIDATES) + [CANARY_PACK]
    for candidate in candidates:
        if candidate and (candidate / "quests.json").is_file():
            return candidate
    raise SystemExit("no quest data found; set WOW_FOREVER_POLESTAR_DATA or pass --data")


class Pack:
    """Read-only view of the polestar data pack."""

    def __init__(self, base: Path):
        self.base = base
        self.quests = self._load(base / "quests.json")
        self.npcs = self._load(base / "npcs.json")
        self.objects = self._load(base / "objects.json", required=False)
        self.zones = self._load(base / "zones.json")

    @staticmethod
    def _load(path: Path, required: bool = True):
        if not path.is_file():
            if required:
                raise SystemExit(f"missing {path}")
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def zone_name(self, zone_id) -> str | None:
        rec = self.zones.get(str(zone_id)) if zone_id is not None else None
        return rec.get("name") if rec else None

    def _entity(self, kind: str, entity_id: int):
        table = self.npcs if kind == "npc" else self.objects
        return table.get(str(entity_id))

    def _endpoint(self, node: dict) -> dict:
        """Resolve one of a quest's ``start``/``end`` nodes to name + zone + point."""
        for kind in ("npc", "object"):
            for entity_id in node.get(kind) or []:
                rec = self._entity(kind, entity_id)
                if not rec:
                    return {"kind": kind, "id": entity_id, "name": None, "zone": None, "point": None}
                spawns = rec.get("spawns") or {}
                # A NPC can spawn in several zones. Pick deterministically (lowest
                # zone id) and say so: an arbitrary dict-order pick would flip the
                # reported zone between runs and between packs.
                zone_ids = sorted(spawns, key=lambda z: int(z))
                zones = [self.zone_name(z) for z in zone_ids]
                first_zone = zone_ids[0] if zone_ids else None
                points = (spawns.get(first_zone) or {}).get("pts") or []
                return {
                    "kind": kind,
                    "id": entity_id,
                    "name": rec.get("name"),
                    "zone": self.zone_name(first_zone),
                    "zone_id": int(first_zone) if first_zone is not None else None,
                    "point": points[0] if points else None,
                    "all_zones": [z for z in zones if z],
                    "spawn_zones": len(zone_ids),
                    "ambiguous": len(zone_ids) > 1,
                }
        return {"kind": None, "id": None, "name": None, "zone": None, "point": None}

    def describe(self, quest_id: int) -> dict:
        rec = self.quests.get(str(quest_id))
        if not rec:
            return {"id": quest_id, "error": "not in quest data"}
        start = self._endpoint(rec.get("start") or {})
        end = self._endpoint(rec.get("end") or {})
        granted_zone = self.zone_name(rec.get("zone"))
        return {
            "id": quest_id,
            "title": rec.get("title"),
            "level": rec.get("level"),
            "accept": start,
            "turnin": end,
            "granted_in": granted_zone,
            "objective_text": rec.get("objectiveText"),
            # The bug this script exists to prevent: turn-in zone assumed to be the quest zone.
            "turnin_zone_differs_from_grant": bool(end.get("zone") and granted_zone and end["zone"] != granted_zone),
        }


CANARIES = {
    # id: (expected turn-in zone, expected granted zone, note)
    3371: ("Searing Gorge", "Ironforge", "granted in the city, handed in at the archaeology unit"),
    4726: ("Burning Steppes", None, "Broodling Essence, handed in to Tinkee Steamboil"),
}

TRAP_FIXTURE = ROOT / "testing/fixtures/turnin-traps"
RECIPE = ROOT / "wow-leveling/router/recipe/char-state-into-polestar-spf.md"


def census(pack: "Pack") -> dict:
    """Classify every quest in the pack by how its turn-in resolves.

    This is the whole-class sweep behind the two canaries: one in five quests in
    Forever is handed in outside the zone it is granted in, so a consumer that
    trusts ``zone`` is wrong that often. The sweep names each one.
    """
    rows = {"quests": 0, "resolvable": 0, "disagreements": [],
            "end_missing": [], "end_nospawn": [], "no_end": []}
    for qid in pack.quests:
        rows["quests"] += 1
        info = pack.describe(int(qid))
        if info.get("error"):
            rows["end_missing"].append(int(qid))
            continue
        rec = pack.quests.get(str(qid)) or {}
        end = rec.get("end") or {}
        if not (end.get("npc") or end.get("object")):
            rows["no_end"].append(int(qid))
            continue
        turn = info["turnin"]
        if turn.get("zone") is None:
            # Either the NPC is absent from the pack or it has no spawn point.
            bucket = "end_missing" if turn.get("name") is None else "end_nospawn"
            rows[bucket].append(int(qid))
            continue
        rows["resolvable"] += 1
        if info["granted_in"] and turn["zone"] != info["granted_in"]:
            rows["disagreements"].append({
                "id": int(qid), "title": info["title"], "grant": info["granted_in"],
                "turnin_zone": turn["zone"], "npc": turn["name"],
                "point": turn["point"], "kind": turn["kind"],
            })
    return rows


def census_digest(disagreements: list[dict]) -> str:
    payload = "\n".join(f"{d['id']}:{d['turnin_zone']}" for d in sorted(disagreements, key=lambda d: d["id"]))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sample_cases(disagreements: list[dict], limit: int = 30) -> list[dict]:
    """A deterministic slice for CI, which has no data pack.

    Spread across turn-in zones rather than taking the first N by id: the point
    is to keep city, capital, cross-continent and repeatable turn-ins all in the
    gate, so a resolver regression on any one shape shows up.
    """
    by_zone: dict[str, list[dict]] = {}
    for row in sorted(disagreements, key=lambda d: d["id"]):
        by_zone.setdefault(row["turnin_zone"], []).append(row)
    picked: list[dict] = []
    for zone in sorted(by_zone):
        picked.extend(by_zone[zone][:2])
    for row in sorted(disagreements, key=lambda d: d["id"]):
        if len(picked) >= limit:
            break
        if row not in picked:
            picked.append(row)
    return sorted(picked[:limit], key=lambda d: d["id"])


def load_trap_fixture() -> dict:
    path = TRAP_FIXTURE / "cases.json"
    if not path.is_file():
        raise SystemExit(f"missing {path}; run --sweep --write-fixture to generate it")
    return json.loads(path.read_text(encoding="utf-8"))


def write_trap_fixture(pack: "Pack", cases: list[dict], counts: dict, digest: str) -> None:
    """Write a self-contained slice: the sampled quests plus every entity they name.

    CI has no vendored pack, so the gate ships its own data: the trap quests, the
    NPCs and objects they end at, and the zones those spawn in.
    """
    TRAP_FIXTURE.mkdir(parents=True, exist_ok=True)
    quests, npcs, objects, zone_ids = {}, {}, {}, set()
    wanted = [c["id"] for c in cases] + [q for q in CANARIES if str(q) not in {str(c["id"]) for c in cases}]
    for quest_id in wanted:
        rec = pack.quests.get(str(quest_id))
        if not rec:
            continue
        quests[str(quest_id)] = rec
        zone_ids.add(rec.get("zone"))
        for side in ("start", "end"):
            node = rec.get(side) or {}
            for kind, table, out in (("npc", pack.npcs, npcs), ("object", pack.objects, objects)):
                for entity_id in node.get(kind) or []:
                    entity = table.get(str(entity_id))
                    if not entity:
                        continue
                    out[str(entity_id)] = entity
                    zone_ids.update((entity.get("spawns") or {}).keys())
    zones = {str(z): pack.zones[str(z)] for z in zone_ids if str(z) in pack.zones}
    for name, payload in (("quests.json", quests), ("npcs.json", npcs),
                          ("objects.json", objects), ("zones.json", zones)):
        (TRAP_FIXTURE / name).write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="")
    doc = {"generated_from": "vendored polestar pack", "census": {**counts, "digest": digest}, "cases": cases}
    (TRAP_FIXTURE / "cases.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="")


def case_failures(pack: "Pack", cases: list[dict]) -> list[str]:
    """Check a pack against expected turn-ins; empty list means all cases hold."""
    failures = []
    for case in cases:
        info = pack.describe(case["id"])
        turn = info.get("turnin") or {}
        if turn.get("zone") != case["turnin_zone"]:
            failures.append(f"{case['id']}: turn-in zone {turn.get('zone')!r}, expected {case['turnin_zone']!r}")
        elif case.get("npc") and turn.get("name") != case["npc"]:
            failures.append(f"{case['id']}: turn-in NPC {turn.get('name')!r}, expected {case['npc']!r}")
        elif case.get("grant") and not info.get("turnin_zone_differs_from_grant"):
            failures.append(f"{case['id']}: grant {case['grant']!r} equals turn-in zone but is not flagged")
    return failures


class BlindPack(Pack):
    """The bug, reinstated: turn-in location falls back to the quest's ``zone``."""

    def describe(self, quest_id: int) -> dict:
        info = dict(super().describe(quest_id))
        rec = self.quests.get(str(quest_id)) or {}
        zone_id = rec.get("zone")
        name = self.zone_name(zone_id)
        turn = dict(info.get("turnin") or {})
        turn["zone"] = name
        turn["zone_id"] = int(zone_id) if zone_id is not None else None
        turn["all_zones"] = [name] if name else []
        info["turnin"] = turn
        info["turnin_zone_differs_from_grant"] = False
        return info


def recipe_lint() -> list[str]:
    """The planning recipe has to send the reader to this resolver.

    The gate covers the code; the recipe covers the prose that gets written from
    it, which is where the wrong answer actually reached the owner (#10).
    """
    if not RECIPE.is_file():
        return [f"recipe missing: {RECIPE}"]
    text = RECIPE.read_text(encoding="utf-8")
    failures = []
    if "quest_endpoints.py" not in text:
        failures.append("recipe never names quest_endpoints.py; a planner cannot know to call it")
    if "turn-in" not in text.lower() and "turnin" not in text.lower():
        failures.append("recipe never speaks about turn-ins")
    return failures


def self_test(pack: Pack) -> int:
    failures = []
    for quest_id, (expect_end, expect_grant, note) in CANARIES.items():
        info = pack.describe(quest_id)
        got_end = (info.get("turnin") or {}).get("zone")
        got_grant = info.get("granted_in")
        if got_end != expect_end:
            failures.append(f"{quest_id}: turn-in zone {got_end!r}, expected {expect_end!r} ({note})")
        if expect_grant is not None and got_grant != expect_grant:
            failures.append(f"{quest_id}: granted zone {got_grant!r}, expected {expect_grant!r}")
    # The regression itself: if turn-in and grant zones were assumed equal, the canary is meaningless.
    if not all((pack.describe(q).get("turnin_zone_differs_from_grant")
                for q in (3371,) if CANARIES[3371][0] != CANARIES[3371][1])):
        failures.append("3371 no longer reports a zone disagreement; the canary has gone blind")

    # The class, not the instance: every sampled trap must resolve to its NPC's zone,
    # against the fixture's own pack slice so the gate runs on a bare clone.
    fixture = load_trap_fixture()
    cases = fixture.get("cases") or []
    trap_pack = Pack(TRAP_FIXTURE)
    if not cases:
        failures.append("trap fixture has no cases; regenerate it with --sweep --write-fixture")
    failures.extend(case_failures(trap_pack, cases))

    # Prove the gate can fail: with the old zone-fallback in place, the same cases must break.
    blind = case_failures(BlindPack(trap_pack.base), cases)
    if not blind:
        failures.append("negative control did not fail under zone-fallback; the trap check is blind")
    missing = [c["id"] for c in cases if str(c["id"]) not in trap_pack.quests]
    if missing:
        failures.append(f"trap fixture pack is missing quests it claims to cover: {missing[:5]}")

    # Structural: the reported zone must be one the NPC actually spawns in, and a
    # multi-zone NPC must resolve the same way twice.
    for case in cases:
        info = trap_pack.describe(case["id"])
        turn = info.get("turnin") or {}
        if turn.get("zone") and turn["zone"] not in (turn.get("all_zones") or []):
            failures.append(f"{case['id']}: turn-in zone {turn['zone']!r} is not among the NPC's spawn zones")
        if turn.get("ambiguous") and turn.get("all_zones") and turn["zone"] != turn["all_zones"][0]:
            failures.append(f"{case['id']}: multi-zone NPC resolved to {turn['zone']!r}, not the deterministic first spawn")
        if trap_pack.describe(case["id"]) != info:
            failures.append(f"{case['id']}: resolution is not stable across two calls")

    # The case that has no answer must not be answered with the quest zone.
    synthetic = Pack.__new__(Pack)
    synthetic.quests = {"900001": {"id": 900001, "title": "no spawn", "zone": 1455, "level": 1,
                                   "start": {"npc": [8256]}, "end": {"npc": [8417]}}}
    synthetic.npcs = {"8417": {"id": 8417, "name": "Dying Archaeologist", "spawns": {}}}
    synthetic.objects = {}
    synthetic.zones = pack.zones
    got = (synthetic.describe(900001).get("turnin") or {}).get("zone")
    if got is not None:
        failures.append(f"a turn-in with no spawn resolved to {got!r}; it must resolve to None, never the quest zone")

    failures.extend(recipe_lint())

    if failures:
        print("FAIL — turn-in resolution")
        for line in failures:
            print(f"  {line}")
        return 2
    print(f"PASS — {len(CANARIES)} canaries, {len(cases)} trap cases, negative control fires, "
          f"no-spawn case refuses, recipe names the resolver")
    return 0



def completed_ids(slug: str) -> list[int]:
    folder = ROOT / "wow-character" / slug
    files = sorted(folder.glob("*-completed-quests.json"))
    if not files:
        raise SystemExit(f"no completed-quest file in {folder}")
    doc = json.loads(files[0].read_text(encoding="utf-8"))
    return sorted(int(q["id"]) for q in doc.get("quests") or [])


def render(rows: list[dict]) -> None:
    for row in rows:
        if row.get("error"):
            print(f"{row['id']:<7} UNRESOLVED — {row['error']}")
            continue
        turn = row["turnin"]
        point = turn.get("point")
        where = turn.get("zone") or "zone unknown"
        if point:
            where += f" {point[0]}, {point[1]}"
        flag = "  (quest zone says %s)" % row["granted_in"] if row.get("turnin_zone_differs_from_grant") else ""
        print(f"{row['id']:<7} {row['title'][:34]:<34} hand in: {turn.get('name') or '?'} — {where}{flag}")


def resolve_name_to_ids(pack: "Pack", names: list[str]) -> list[tuple[str, int | None, str | None]]:
    """Resolve quest titles to IDs. Returns (name, id, error) tuples.

    A name that exactly matches one quest title resolves to that ID.
    Trailing "..." in titles is ignored for matching.
    A name that matches multiple quests returns the candidates (ambiguous).
    A name that matches no quest returns None.
    """
    results: list[tuple[str, int | None, str | None]] = []
    for name in names:
        if not name.strip():
            continue
        candidates: list[tuple[int, str]] = []
        name_lower = name.lower().strip()
        # Normalize name: strip trailing "..." and extra punctuation
        name_norm = name_lower.rstrip("...").rstrip(".").rstrip()

        for qid, rec in pack.quests.items():
            title = rec.get("title", "") or ""
            title_lower = title.lower()
            # Normalize title: strip trailing "..." for matching
            title_norm = title_lower.rstrip("...").rstrip(".").rstrip()
            if title_norm == name_norm:
                candidates.append((int(qid), title))

        if not candidates:
            results.append((name, None, f"no quest matches '{name}'"))
        elif len(candidates) == 1:
            results.append((name, candidates[0][0], None))
        else:
            # Multiple matches: list them but don't pick
            matched_titles = ", ".join(f"\"{t}\"" for _, t in sorted(candidates, key=lambda x: x[0]))
            results.append((name, None, f"ambiguous: {len(candidates)} quests match '{name}' ({matched_titles})"))
    return results


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Resolve where a quest is accepted and handed in, from end.npc spawns.")
    ap.add_argument("--ids", help="comma-separated quest ids")
    ap.add_argument("--names", help="comma-separated quest titles (resolves to IDs from quest data)")
    ap.add_argument("--from-state", metavar="SLUG", help="use a character's completed quests")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--sweep", action="store_true",
                    help="classify every quest in the pack by how its turn-in resolves")
    ap.add_argument("--write-fixture", action="store_true",
                    help="with --sweep: rewrite the CI trap fixture from this pack")
    ap.add_argument("--data", metavar="DIR", help="data pack directory (default: vendored, else canary slice)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    # The self-test proves the resolution rule, so it runs against the committed
    # canary slice unless a pack is named explicitly.
    base = Path(args.data) if args.data else (CANARY_PACK if args.self_test else None)
    pack = Pack(data_dir(str(base) if base else None))
    if args.self_test:
        return self_test(pack)

    if args.sweep:
        rows = census(pack)
        digest = census_digest(rows["disagreements"])
        if args.write_fixture:
            counts = {k: (len(v) if isinstance(v, list) else v) for k, v in rows.items()}
            write_trap_fixture(pack, sample_cases(rows["disagreements"]), counts, digest)
            print(f"wrote {TRAP_FIXTURE} (digest {digest[:12]})")
        if args.json:
            print(json.dumps({"census": {k: (len(v) if isinstance(v, list) else v)
                                         for k, v in rows.items()},
                              "digest": digest,
                              "disagreements": rows["disagreements"],
                              "end_missing": rows["end_missing"],
                              "end_nospawn": rows["end_nospawn"],
                              "no_end": rows["no_end"]}, indent=1))
        else:
            share = (len(rows["disagreements"]) / rows["resolvable"] * 100) if rows["resolvable"] else 0.0
            print(f"quests {rows['quests']}, resolvable {rows['resolvable']}")
            print(f"turn-in zone differs from the quest's zone: {len(rows['disagreements'])} "
                  f"({share:.1f}% of resolvable)")
            print(f"end npc missing from pack: {len(rows['end_missing'])}")
            print(f"end npc with no spawn: {len(rows['end_nospawn'])}")
            print(f"quests with no end node: {len(rows['no_end'])}")
            print(f"digest {digest}")
        return 0

    # Handle name-based resolution first, then ID-based
    if args.names:
        name_list = [n.strip() for n in args.names.split(",") if n.strip()]
        name_results = resolve_name_to_ids(pack, name_list)
        # Filter out names that didn't resolve (either ambiguous or not found)
        resolved: list[int] = []
        errors: list[dict] = []
        for name, quest_id, error in name_results:
            if quest_id is not None:
                resolved.append(quest_id)
            else:
                errors.append({"name": name, "error": error})
        if not resolved and errors:
            # No names resolved: print errors and exit
            for err in errors:
                print(f"UNRESOLVED — {err['error']}")
            return 1
        # Process resolved quests
        rows = [pack.describe(q) for q in dict.fromkeys(resolved)]
        # Append any resolution errors
        for err in errors:
            rows.append({"id": None, "name": err["name"], "error": err["error"]})
    else:
        ids: list[int] = []
        if args.ids:
            ids += [int(x) for x in args.ids.replace(" ", "").split(",") if x]
        if args.from_state:
            ids += completed_ids(args.from_state)
        if not ids:
            ap.error("give --ids, --names, --from-state or --self-test")
        rows = [pack.describe(q) for q in dict.fromkeys(ids)]

    if args.json:
        print(json.dumps(rows, indent=1))
    else:
        render(rows)
    return 1 if any(r.get("error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
