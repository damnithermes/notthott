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
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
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
                # A NPC can spawn in several zones; report the first, plus all of them.
                zones = [self.zone_name(z) for z in spawns]
                first_zone = next((z for z in spawns), None)
                points = (spawns.get(first_zone) or {}).get("pts") or []
                return {
                    "kind": kind,
                    "id": entity_id,
                    "name": rec.get("name"),
                    "zone": self.zone_name(first_zone),
                    "zone_id": int(first_zone) if first_zone is not None else None,
                    "point": points[0] if points else None,
                    "all_zones": [z for z in zones if z],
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
    if failures:
        print("FAIL — turn-in resolution")
        for line in failures:
            print(f"  {line}")
        return 2
    print(f"PASS — {len(CANARIES)} turn-in canaries, including a grant/end zone disagreement")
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


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Resolve where a quest is accepted and handed in, from end.npc spawns.")
    ap.add_argument("--ids", help="comma-separated quest ids")
    ap.add_argument("--from-state", metavar="SLUG", help="use a character's completed quests")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--data", metavar="DIR", help="data pack directory (default: vendored, else canary slice)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    # The self-test proves the resolution rule, so it runs against the committed
    # canary slice unless a pack is named explicitly.
    base = Path(args.data) if args.data else (CANARY_PACK if args.self_test else None)
    pack = Pack(data_dir(str(base) if base else None))
    if args.self_test:
        return self_test(pack)

    ids: list[int] = []
    if args.ids:
        ids += [int(x) for x in args.ids.replace(" ", "").split(",") if x]
    if args.from_state:
        ids += completed_ids(args.from_state)
    if not ids:
        ap.error("give --ids, --from-state or --self-test")

    rows = [pack.describe(q) for q in dict.fromkeys(ids)]
    if args.json:
        print(json.dumps(rows, indent=1))
    else:
        render(rows)
    return 1 if any(r.get("error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
