#!/usr/bin/env python3
"""char_guide.py — turn a wow-character state folder into an on-demand leveling guide.

Consumes only what the character folder already holds (completed quest log +
armory snapshot) and Polestar's own reference data; the route comes from
`polestar.js draft --done <completed ids>`. No forge build, no LLM, no network.

Pipeline (the executable form of router/recipe/char-state-into-polestar-spf.md):
  1. read state: *-completed-quests.json, wow-armory-*.json, .lastsynced, .quests-source
     (age comes from the armory capture stamp; .lastsynced is the fallback)
  2. refuse when the state cannot support a plan (named reason, exit 3)
  3. gate completed ids against polestar's data/forever/quests.json
     (unknown ids are dropped and reported: old dump ids can predate Forever)
  4. walk the faction/race guide chain to pick the zones for the character's level
  5. `node tools/polestar.js draft ... --done <ids>` -> .guide
  6. validate the draft: every id must resolve, no completed quest may leak back in
  7. write out/<slug>/guide.guide + evidence.json (+ plan.md)

Exit codes
  0 plan written
  3 refused (state cannot support a plan; reason in evidence)
  4 the draft failed validation (unknown ids in the guide, completed ids leaked)
  2 usage error

Staleness is reported, never fatal (owner decision 2026-12-02).
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# The workspace root: an explicit override wins, else the directory this script
# lives in decides. Never hardcode an absolute path; the same tree has to run on
# Windows, macOS and Linux.
ROOT = Path(os.environ.get("WOW_FOREVER_HOME") or Path(__file__).resolve().parents[3])
CHARACTERS = ROOT / "wow-character"
POLESTAR = ROOT / "wow-leveling/router/polestar/polestar"
GUIDES = POLESTAR / "guides/forever"
DATA = POLESTAR / "data/forever"
OUT = ROOT / "wow-leveling/out"

STALE_WARN_DAYS = 1
RACES = ("Human", "Dwarf", "Gnome", "NightElf", "Orc", "Troll", "Tauren",
         "Undead", "Skyborne")
FACTIONS = ("Alliance", "Horde")


class Refusal(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def parse_utc(text):
    """Parse an ISO stamp with Z or an offset; None when it is not one."""
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        stamp = datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=datetime.timezone.utc)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- state

def load_state(state_dir):
    folder = Path(state_dir)
    if not folder.is_dir():
        raise Refusal("no_state_folder", f"no character folder at {folder}")

    armory_files = sorted(folder.glob("wow-armory-*.json"))
    if not armory_files:
        raise Refusal("no_armory", "folder has no wow-armory-*.json")
    if len(armory_files) > 1:
        raise Refusal("armory_ambiguous",
                      f"{len(armory_files)} armory files: "
                      + ", ".join(p.name for p in armory_files))
    try:
        armory = json.loads(armory_files[0].read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refusal("armory_corrupt", f"{armory_files[0].name} is not JSON: {exc}")
    identity = armory.get("identity") or {}
    missing = [k for k in ("name", "race", "class", "faction", "level") if not identity.get(k)]
    if missing:
        raise Refusal("identity_incomplete", f"armory identity misses {', '.join(missing)}")

    marker_path = folder / ".quests-source"
    marker = marker_path.read_text(encoding="utf-8").strip() if marker_path.exists() else None
    quest_files = sorted(folder.glob("*-completed-quests.json"))
    if not quest_files:
        raise Refusal("no_quest_state",
                      "no completed-quests file (armory-only character: run --dump first)")
    if len(quest_files) > 1:
        raise Refusal("quest_state_ambiguous",
                      f"{len(quest_files)} completed-quests files: "
                      + ", ".join(p.name for p in quest_files))
    if marker == "armory":
        raise Refusal("no_quest_state", ".quests-source says armory, so there is no quest log")

    try:
        quest_doc = json.loads(quest_files[0].read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refusal("quest_state_corrupt", f"{quest_files[0].name} is not JSON: {exc}")
    quests = quest_doc.get("quests")
    if not isinstance(quests, list):
        raise Refusal("quest_state_shape", "completed-quests has no 'quests' list")

    ids = []
    for row in quests:
        if isinstance(row, dict):
            value = row.get("id")
        else:
            value = row
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise Refusal("quest_state_shape", f"quest row without a usable id: {row!r}")
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            raise Refusal("quest_state_shape", f"non-numeric quest id: {value!r}")
    if not ids:
        raise Refusal("empty_quest_log", "completed-quests lists zero quests")

    last_path = folder / ".lastsynced"
    lastsynced = last_path.read_text(encoding="utf-8").strip() if last_path.exists() else None

    # Age belongs to the capture, not the import: a week-old dump imported
    # today has a fresh .lastsynced and stale contents. .lastsynced is the
    # fallback for folders written before the armory carried a stamp.
    captured = identity.get("lastUpdated")
    captured_at = parse_utc(captured)
    synced_at = parse_utc(lastsynced)
    if captured_at:
        anchor, age_source = captured_at, "capture"
    elif synced_at:
        anchor, age_source = synced_at, "lastsynced"
    else:
        anchor, age_source = None, None
    age_days = round((now_utc() - anchor).total_seconds() / 86400, 2) if anchor else None

    return {
        "folder": folder,
        "armory": armory,
        "identity": identity,
        "quest_doc": quest_doc,
        "quest_file": quest_files[0],
        "quests_source": marker,
        "completed_ids": ids,
        "declared_completed": quest_doc.get("completed_count"),
        "unresolved_ids": quest_doc.get("unresolved_ids") or [],
        "lastsynced": lastsynced,
        "captured": captured,
        "age_days": age_days,
        "age_source": age_source,
    }


def normalize_race(race):
    text = race.lower().replace(" ", "")
    for known in RACES:
        if known.lower() in text:
            return known
    raise Refusal("unknown_race", f"armory race {race!r} is not one of {', '.join(RACES)}")


def normalize_faction(faction):
    for known in FACTIONS:
        if known.lower() == (faction or "").lower():
            return known
    raise Refusal("unknown_faction", f"armory faction {faction!r} is not Alliance or Horde")


# ---------------------------------------------------------------- guides

HEADER = re.compile(r"^(guide|levels|zone|faction|next|race|class)\s+(.+)$")


def load_guides():
    """Every .guide header in the pack, keyed by its id."""
    pack = {}
    for path in GUIDES.rglob("*.guide"):
        head = {}
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[:20]:
            m = HEADER.match(line)
            if m:
                head[m.group(1)] = m.group(2).strip()
        if "guide" in head and "levels" in head:
            # some headers carry a trailing faction ("levels 45-58 Horde"): take the numbers
            nums = [int(n) for n in re.findall(r"\d+", head["levels"])][:2]
            head["min"], head["max"] = nums[0], nums[-1]
            head["path"] = path
            head["race_dir"] = path.parent.name if path.parent.name in (
                "human", "dwarf", "gnome", "nightelf", "orc", "troll", "tauren",
                "undead", "skyborne") else None
            pack[head["guide"]] = head
    return pack


def chain_for(pack, faction, race, level):
    """The guide chain for this faction/race, from the character's band to the end."""
    starters = [g for g in pack.values()
                if (g.get("faction") or "").lower() == faction.lower()
                and (g.get("race_dir") or "").lower() == race.lower()]
    if not starters:
        raise Refusal("no_race_chain", f"no guides for {faction} {race}")
    first = min(starters, key=lambda g: g["min"])

    chain, seen = [], set()
    current = first
    while current and current["guide"] not in seen:
        seen.add(current["guide"])
        chain.append(current)
        nxt = current.get("next")
        current = pack.get(nxt) if nxt else None

    for index, guide in enumerate(chain):
        if guide["min"] <= level <= guide["max"]:
            return chain[index:]
    upcoming = [g for g in chain if g["min"] > level]
    if not upcoming:
        raise Refusal("no_guide_for_level",
                      f"level {level} is past the end of the {race} chain ({chain[-1]['guide']})")
    return chain[chain.index(min(upcoming, key=lambda g: g["min"])):]


# ---------------------------------------------------------------- exclusions

# Players type zone names; the dump and the guides both use curly apostrophes
# (Un'Goro) and stray dashes. Match on a folded form so `un'goro crater`,
# "Un'Goro Crater" and a pasted U+2019 all mean the same zone.
ZONE_PUNCT = str.maketrans({"\u2019": "'", "\u2018": "'", "\u2013": "-", "\u2014": "-"})


def normalize_zone(name):
    return " ".join((name or "").translate(ZONE_PUNCT).split()).casefold()


def split_zones(values):
    """Flatten repeatable flags and comma lists into bare zone names."""
    out = []
    for value in values or []:
        out.extend(part.strip() for part in (value or "").split(",") if part.strip())
    return out


def resolve_zone_names(pack, requested):
    """Canonical zone names, or a refusal naming the typo.

    An exclusion that silently matches nothing is the failure mode worth
    guarding: the user believes the zone is skipped and the plan still routes
    through it. Unknown names refuse instead.
    """
    known = {}
    for guide in pack.values():
        zone = guide.get("zone")
        if zone:
            known.setdefault(normalize_zone(zone), zone)
    unknown = [z for z in requested if normalize_zone(z) not in known]
    if unknown:
        sample = ", ".join(sorted(known.values())[:12])
        raise Refusal("unknown_zone",
                      f"no guide zone matches {', '.join(map(repr, unknown))}; "
                      f"known zones include: {sample}")
    return [known[normalize_zone(z)] for z in dict.fromkeys(normalize_zone(z) for z in requested)]


def apply_exclusions(chain, zones):
    """Split the level-ordered chain into kept guides and excluded ones.

    Ordering already happened in chain_for (it followed the `next` headers), and
    the draft loop derives each guide's --next from the *surviving* list by
    position, never from the header. So dropping a middle guide relinks 1 -> 3
    with no header edit; there is no linked list left to repair.
    """
    wanted = {normalize_zone(z) for z in zones}
    kept, dropped = [], []
    for guide in chain:
        (dropped if normalize_zone(guide.get("zone")) in wanted else kept).append(guide)
    return kept, dropped


def dangling_next(records):
    """Guide ids whose --next points at a guide this run did not draft.

    The positional derivation makes this impossible by construction; the check
    exists so a future refactor that reintroduces header-based linking fails
    loudly instead of emitting a pack with links into nowhere.
    """
    drafted = {r["id"] for r in records}
    return [r["id"] for r in records
            if r.get("next") is not None and r["next"] not in drafted]


def guide_quest_ids(path):
    ids = set()
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = QUEST_LINE.match(line)
        if m:
            ids.add(int(m.group(1)))
    return ids


def forfeit_report(dropped, quest_db, completed):
    """What the exclusion costs: open quests and their exact DB XP, per guide."""
    done = {int(i) for i in completed}
    rows, total_xp, total_open = [], 0, 0
    for guide in dropped:
        open_ids = sorted(guide_quest_ids(guide["path"]) - done)
        quest_xp = 0
        for qid in open_ids:
            value = (quest_db.get(str(qid)) or {}).get("xp")
            if isinstance(value, int) and not isinstance(value, bool):
                quest_xp += value
        total_xp += quest_xp
        total_open += len(open_ids)
        rows.append({"guide": guide["guide"], "zone": guide.get("zone"),
                     "open_quests": len(open_ids), "quest_xp": quest_xp,
                     "quest_ids": open_ids[:40]})
    return {"guides": rows, "open_quests": total_open, "quest_xp": total_xp}


# ---------------------------------------------------------------- gate + draft

def gate_ids(ids, quest_db):
    known, unknown = [], []
    for qid in dict.fromkeys(ids):
        (known if str(qid) in quest_db else unknown).append(qid)
    return known, unknown


def run_draft(faction, race, klass, zones, low, high, done_ids, out_file, guide_id, next_id):
    """One polestar draft call; a guide is one zone, so it can play end to end."""
    args = ["node", "tools/polestar.js", "draft",
            "--faction", faction, "--race", race, "--class", klass,
            "--levels", f"{low}-{high}",
            "--id", guide_id,
            "--out", str(out_file), "--quiet"]
    if done_ids is not None:
        args += ["--done", ",".join(str(i) for i in done_ids)]
    for zone in zones:
        args += ["--zone", zone]
    if next_id:
        args += ["--next", next_id]
    started = time.time()
    proc = subprocess.run(args, cwd=POLESTAR, capture_output=True, text=True)
    return proc, round(time.time() - started, 2)


PLAYTEST_SUMMARY = re.compile(r"playtest --honest (ok|failed): (\d+) guides?: (\d+) fails?")


def run_playtest(pack_dir):
    """Polestar's own semantic oracle: plays every guide in the pack."""
    started = time.time()
    proc = subprocess.run(["node", "tools/polestar.js", "playtest",
                           "--pack", str(pack_dir), "--honest"],
                          cwd=POLESTAR, capture_output=True, text=True)
    text = (proc.stdout or "") + (proc.stderr or "")
    fails = [line for line in text.splitlines() if re.match(r"R\d (fail|stuck) ", line)]
    summary = PLAYTEST_SUMMARY.search(text)
    return {
        "ok": bool(summary and summary.group(1) == "ok"),
        "guides": int(summary.group(2)) if summary else 0,
        "fails": int(summary.group(3)) if summary else None,
        "seconds": round(time.time() - started, 2),
        "lines": fails[:40],
        "tail": text.strip().splitlines()[-1][:400] if text.strip() else "",
    }


QUEST_LINE = re.compile(r"^\s*(?:accept|turnin)\s+(\d+)")
STEP_LINE = re.compile(r"^step ")


def inspect_draft(path, quest_db, completed):
    ids, steps = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if STEP_LINE.match(line):
            steps += 1
        m = QUEST_LINE.match(line)
        if m:
            ids.append(int(m.group(1)))
    return {
        "steps": steps,
        "quest_ids": ids,
        "distinct_quests": len(set(ids)),
        "unknown": sorted({i for i in set(ids) if str(i) not in quest_db}),
        "completed_leaks": sorted(set(ids) & set(completed)),
    }


def state_line(source):
    """One line naming the clock the age came from, for the human-facing plan."""
    age = source.get("age_days")
    age_text = f"{age} d old at generation" if isinstance(age, (int, float)) else "age unknown"
    return (f"- state: {age_text} (captured {source.get('captured') or 'unreadable'}, "
            f"imported {source.get('lastsynced') or 'unreadable'}, "
            f"aged from {source.get('age_source') or 'no stamp'})")


def plan_markdown(evidence):
    lines = [
        f"# {evidence['character']} — on-demand leveling guide",
        "",
        f"Generated {evidence['generated']} from `{evidence['state_folder']}` "
        f"with `polestar draft` (no forge, no model in the loop).",
        "",
        f"- level {evidence['level']} {evidence['race']} {evidence['class']} ({evidence['faction']})",
        state_line(evidence["source"]),
        f"- guide chain start: {evidence['chain'][0]}",
        f"- zones: {', '.join(evidence['zones'])}",
        f"- completed ids: {evidence['gate']['completed']} "
        f"({evidence['gate']['known']} known, {len(evidence['gate']['unknown'])} unknown dropped)",
        f"- drafted: {evidence['draft']['distinct_quests']} quests in {evidence['draft']['steps']} "
        f"steps across {len(evidence['draft']['guides'])} guides",
        f"- playtest --honest: "
        + ("skipped" if evidence['playtest']['fails'] is None
           else f"{evidence['playtest']['fails']} fails ({evidence['playtest']['seconds']}s)"),
        "",
    ]
    if evidence["warnings"]:
        lines += ["## Warnings", ""] + [f"- {w}" for w in evidence["warnings"]] + [""]
    lines += ["## Guides", ""]
    for record in evidence["draft"]["guides"]:
        lines.append(f"- `{record['id']}` ({record['zone']}, levels {record['levels']}, "
                     f"{record['quests']} quests) — `{record['file']}`")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- main

def build(args):
    state = load_state(args.state_dir or CHARACTERS / args.char)
    identity = state["identity"]
    race = normalize_race(identity["race"])
    faction = normalize_faction(identity["faction"])
    level = int(identity["level"])

    if args.ignore_done:
        state = dict(state, completed_ids=[])
    quest_db = json.loads((DATA / "quests.json").read_text(encoding="utf-8"))
    quest_db = {str(k): (v if isinstance(v, dict) else {}) for k, v in quest_db.items()}
    known_ids, unknown_ids = gate_ids(state["completed_ids"], quest_db)
    if not known_ids and not args.ignore_done:
        raise Refusal("no_known_quests", "every completed id is unknown to the quest DB")

    pack = load_guides()
    chain = chain_for(pack, faction, race, level)
    warnings = []
    exclude_requested = split_zones(args.exclude_zone)
    excluded = resolve_zone_names(pack, exclude_requested) if exclude_requested else []
    chain, excluded_guides = apply_exclusions(chain, excluded)
    if excluded and not excluded_guides:
        warnings.append("excluded zone(s) not in this character's chain: "
                        + ", ".join(excluded))
    if not chain:
        raise Refusal("nothing_to_plan",
                      f"every guide in the {race} chain is excluded ({', '.join(excluded)})")
    if args.max_guides:
        chain = chain[:args.max_guides]
    zones = list(dict.fromkeys(g["zone"] for g in chain if g.get("zone")))

    forfeit = None
    if excluded_guides:
        forfeit = forfeit_report(excluded_guides, quest_db, state["completed_ids"])
        if args.exclude_hard:
            # strict mode: log that a zone was skipped, but do not advertise the
            # XP waiting there. The audit trail keeps the counts; the plan stops
            # dangling the content in front of the player.
            forfeit = {"guides": [{"guide": r["guide"], "zone": r["zone"],
                                   "open_quests": r["open_quests"]} for r in forfeit["guides"]],
                       "open_quests": forfeit["open_quests"],
                       "quest_xp": None, "hard": True}
        else:
            warnings.append(
                f"excluded {', '.join(excluded)} (soft): {forfeit['open_quests']} open quests, "
                f"{forfeit['quest_xp']:,} XP of open work in that zone is not in this plan")

    if unknown_ids:
        warnings.append(f"{len(unknown_ids)} completed ids are unknown to the quest DB and were "
                        f"dropped: {', '.join(map(str, unknown_ids[:10]))}"
                        + (" …" if len(unknown_ids) > 10 else ""))
    if state["unresolved_ids"]:
        warnings.append(f"state carries {len(state['unresolved_ids'])} unresolved ids "
                        f"(flagged by the importer, not used here)")
    quest_levels = []
    for qid in known_ids:
        quest_level = quest_db[str(qid)].get("level")
        if isinstance(quest_level, int) and not isinstance(quest_level, bool):
            quest_levels.append(quest_level)
    max_quest_level = max(quest_levels) if quest_levels else None
    if max_quest_level is not None and level - max_quest_level > 15:
        warnings.append(f"level/quest mismatch: character level {level} but the highest completed "
                        f"quest is level {max_quest_level} (state may belong to another character)")
    age_value = state.get("age_days")
    age: float | None = (float(age_value)
                         if isinstance(age_value, (int, float)) and not isinstance(age_value, bool)
                         else None)
    if age is None:
        warnings.append("no readable capture stamp and no readable .lastsynced")
    else:
        if state["age_source"] == "lastsynced":
            warnings.append("armory has no readable capture stamp; age falls back to "
                            ".lastsynced (import time)")
        if age < 0:
            warnings.append(f"capture stamp is {-age} days in the future (clock skew in the dump?)")
        elif age > STALE_WARN_DAYS:
            warnings.append(f"state is {age} days old (warn threshold {STALE_WARN_DAYS}d, "
                            f"age from {state['age_source']})")

    slug = state["folder"].name
    out_dir = Path(args.out) if args.out else OUT / slug
    guides_dir = out_dir / "guides"
    evidence_file = out_dir / "evidence.json"

    if args.dry_run:
        return {
            "ok": True, "dry_run": True, "character": slug, "level": level,
            "race": race, "class": identity["class"], "faction": faction,
            "chain": [g["guide"] for g in chain], "zones": zones,
            "exclusions": {"zones": excluded, "hard": bool(args.exclude_hard),
                           "dropped_guides": [g["guide"] for g in excluded_guides],
                           "forfeit": forfeit},
            "gate": {"completed": len(state["completed_ids"]), "known": len(known_ids),
                     "unknown": unknown_ids},
            "captured": state["captured"],
            "lastsynced": state["lastsynced"],
            "age_days": age,
            "age_source": state["age_source"],
            "warnings": warnings,
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    guides_dir.mkdir(parents=True, exist_ok=True)
    for stale in guides_dir.glob("*.guide"):
        stale.unlink()
    (out_dir / "pack.json").write_text(json.dumps({
        "id": slug, "title": f"{slug} on-demand", "version": "0.0.1",
        "license": "private", "author": "char_guide"}) + "\n", encoding="utf-8", newline="")

    # One guide per chain step: a multi-zone single guide has no travel lines
    # between zones and playtest rejects it (measured: 77 fails on Douglas).
    records, seconds = [], 0.0
    steps = distinct = 0
    quest_union = set()
    all_unknown, all_leaks = set(), set()
    for index, guide in enumerate(chain):
        name = guide["guide"].split("/")[-1]
        prefix = args.id_prefix or slug
        guide_id = f"{prefix}/{index:02d}-{name}"
        next_id = None if args.no_next else (
            f"{prefix}/{index + 1:02d}-{chain[index + 1]['guide'].split('/')[-1]}"
            if index + 1 < len(chain) else None)
        low = max(guide["min"], level) if index == 0 else guide["min"]
        out_file = guides_dir / f"{index:02d}-{name}.guide"
        proc, secs = run_draft(faction, race, identity["class"],
                               [guide["zone"]] if guide.get("zone") else zones,
                               low, guide["max"],
                               None if args.ignore_done else known_ids,
                               out_file, guide_id, next_id)
        seconds += secs
        if proc.returncode != 0 or not out_file.exists():
            raise Refusal("draft_failed",
                          (proc.stderr or proc.stdout or f"polestar draft produced no guide for {name}").strip()[:600])
        report = inspect_draft(out_file, quest_db, set(state["completed_ids"]))
        all_unknown.update(report["unknown"])
        all_leaks.update(report["completed_leaks"])
        steps += report["steps"]
        distinct += len(set(report["quest_ids"]))
        quest_union.update(report["quest_ids"])
        records.append({"guide": guide["guide"], "id": guide_id, "file": str(out_file),
                        "levels": f"{low}-{guide['max']}", "zone": guide.get("zone"),
                        "next": next_id,
                        "steps": report["steps"], "quests": len(set(report["quest_ids"])),
                        "sha256": sha256(out_file)})

    loose_links = dangling_next(records)
    if loose_links:
        raise Refusal("dangling_next",
                      "guides point at a guide this run did not draft: "
                      + ", ".join(loose_links))

    playtest = ({"ok": None, "guides": 0, "fails": None, "seconds": 0.0,
                 "lines": [], "tail": "skipped (--no-playtest)"}
                if args.no_playtest else run_playtest(out_dir))
    report = {"steps": steps, "distinct_quests": distinct,
              "quest_ids": sorted(quest_union),
              "unknown": sorted(all_unknown), "completed_leaks": sorted(all_leaks)}

    evidence = {
        "character": slug,
        "generated": now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "state_folder": str(state["folder"]),
        "source": {
            "quest_file": state["quest_file"].name,
            "quests_source": state["quests_source"] or "unknown",
            "armory_file": f"wow-armory-{slug}.json",
            "captured": state["captured"],
            "lastsynced": state["lastsynced"],
            "age_days": age,
            "age_source": state["age_source"],
        },
        "level": level, "race": race, "class": identity["class"], "faction": faction,
        "chain": [g["guide"] for g in chain],
        "zones": zones,
        "exclusions": {"zones": excluded, "hard": bool(args.exclude_hard),
                       "dropped_guides": [g["guide"] for g in excluded_guides],
                       "forfeit": forfeit},
        "gate": {"completed": len(state["completed_ids"]), "known": len(known_ids),
                 "unknown": unknown_ids,
                 "max_completed_quest_level": max_quest_level,
                 "declared_completed": state["declared_completed"]},
        "draft": {"seconds": seconds, "guides": records, **report},
        "playtest": playtest,
        "warnings": warnings,
        "guide_files": [r["file"] for r in records],
        "guide_sha256": hashlib.sha256(
            "".join(r["sha256"] for r in records).encode("utf-8")).hexdigest(),
    }
    if report["unknown"]:
        evidence["error"] = "unknown_quest_ids_in_guide"
        evidence_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="")
        raise SystemExit(4)
    if report["completed_leaks"]:
        evidence["error"] = "completed_ids_leaked_into_guide"
        evidence_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="")
        raise SystemExit(4)
    if playtest["fails"]:
        evidence["warnings"].append(
            f"playtest reports {playtest['fails']} playable defects in the drafted guides "
            f"(class B: drafter output, see playtest.lines)")

    evidence["ok"] = True
    evidence_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="")
    (out_dir / "plan.md").write_text(plan_markdown(evidence), encoding="utf-8", newline="")
    if args.strict_playtest and playtest["fails"]:
        return evidence | {"strict_failed": True}
    return evidence


def self_test():
    """Pure-function checks for the exclusion path. No node, no state, no network."""
    import tempfile

    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    # -- zone name folding
    check("normalize folds case/space/curly apostrophe",
          normalize_zone("  Un\u2019Goro   CRATER ") == "un'goro crater",
          normalize_zone("  Un\u2019Goro   CRATER "))
    check("split flattens repeatable + comma lists",
          split_zones(["Un'Goro Crater, Felwood", " Azshara "]) ==
          ["Un'Goro Crater", "Felwood", "Azshara"])
    check("split tolerates empties", split_zones(["", None, " , "]) == [])

    # -- canonical resolution
    pack = {
        "a": {"guide": "a", "zone": "Un'Goro Crater"},
        "b": {"guide": "b", "zone": "Felwood"},
        "c": {"guide": "c", "zone": "Winterspring"},
    }
    check("resolve returns canonical spelling",
          resolve_zone_names(pack, ["un'goro crater"]) == ["Un'Goro Crater"])
    check("resolve dedupes case variants",
          resolve_zone_names(pack, ["Felwood", "felwood"]) == ["Felwood"])
    try:
        resolve_zone_names(pack, ["Ungoro"])
        check("unknown zone refuses", False, "no Refusal raised")
    except Refusal as exc:
        check("unknown zone refuses", exc.code == "unknown_zone", exc.code)

    # -- ordering + relink, which is the risk this feature carries
    chain = [dict(pack["a"]), dict(pack["b"]), dict(pack["c"])]
    kept, dropped = apply_exclusions(chain, ["Felwood"])
    check("middle exclusion keeps order", [g["guide"] for g in kept] == ["a", "c"],
          str([g["guide"] for g in kept]))
    check("middle exclusion reports what it dropped",
          [g["guide"] for g in dropped] == ["b"])
    records = [{"id": f"p/{i:02d}-{g['guide']}",
                "next": (f"p/{i + 1:02d}-{kept[i + 1]['guide']}" if i + 1 < len(kept) else None)}
               for i, g in enumerate(kept)]
    check("surviving list relinks a -> c",
          records[0]["next"] == "p/01-c" and records[1]["next"] is None,
          f"{records[0]['next']} / {records[1]['next']}")
    check("no dangling next after relink", dangling_next(records) == [])
    first, _ = apply_exclusions(chain, ["Un'Goro Crater"])
    last, _ = apply_exclusions(chain, ["Winterspring"])
    both, _ = apply_exclusions(chain, ["Un'Goro Crater", "Winterspring"])
    check("first exclusion", [g["guide"] for g in first] == ["b", "c"])
    check("last exclusion", [g["guide"] for g in last] == ["a", "b"])
    check("partial exclusion keeps the survivor", [g["guide"] for g in both] == ["b"])
    none, dropped_all = apply_exclusions(chain, ["Un'Goro Crater", "Felwood", "Winterspring"])
    check("all excluded yields empty chain", none == [] and len(dropped_all) == 3,
          f"{none} / {len(dropped_all)}")
    check("unknown zone in chain is not dropped",
          [g["guide"] for g in apply_exclusions(chain, ["Silithus"])[0]] == ["a", "b", "c"])
    check("planted dangling next is caught",
          dangling_next([{"id": "p/00-a", "next": "p/99-ghost"}]) == ["p/00-a"])

    # -- forfeit accounting
    with tempfile.TemporaryDirectory() as tmp:
        guide_path = Path(tmp) / "sample.guide"
        guide_path.write_text(
            "# Un'Goro Crater\n"
            "accept 100\n"
            "turnin 101\n"
            "accept 102\n"
            "step walk\n", encoding="utf-8", newline="")
        fake_db = {"100": {"xp": 4900}, "101": {"xp": 2800}, "102": {"xp": True}}
        report = forfeit_report([{"guide": "x", "zone": "Un'Goro Crater",
                                  "path": guide_path}], fake_db, [101])
        check("forfeit counts only open quests", report["open_quests"] == 2,
              str(report["open_quests"]))
        check("forfeit skips completed ids", 101 not in report["guides"][0]["quest_ids"])
        check("forfeit ignores boolean xp", report["quest_xp"] == 4900,
              str(report["quest_xp"]))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "char_guide").splitlines()[0])
    ap.add_argument("--char", help="character slug under wow-character/")
    ap.add_argument("--state-dir", help="state folder override (fuzz copies)")
    ap.add_argument("--out", help="output folder (default wow-leveling/out/<slug>)")
    ap.add_argument("--dry-run", action="store_true", help="plan the run, write nothing")
    ap.add_argument("--exclude-zone", action="append", default=[], metavar="ZONE",
                    help="skip this zone (repeatable, comma-tolerant). Session-scoped: "
                         "nothing is written to the character folder")
    ap.add_argument("--exclude-hard", action="store_true",
                    help="strict: also suppress the forfeited-zone XP report, so the plan "
                         "stops pointing back at content the player asked to leave")
    ap.add_argument("--self-test", action="store_true",
                    help="run the exclusion self-test and exit")
    ap.add_argument("--strict-playtest", action="store_true",
                    help="exit 5 when polestar's playtest finds unplayable steps")
    ap.add_argument("--no-playtest", action="store_true",
                    help="skip the playtest call (the torture loop batches it)")
    ap.add_argument("--no-next", action="store_true",
                    help="omit next links (pack merged from many characters)")
    ap.add_argument("--id-prefix", help="guide id prefix (default: the character slug)")
    ap.add_argument("--ignore-done", action="store_true",
                    help="draft as if nothing was completed (differential oracle)")
    ap.add_argument("--max-guides", type=int, default=0,
                    help="draft at most N guides from the band start (torture: 1)")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.char and not args.state_dir:
        print("ERROR: --char or --state-dir is required", file=sys.stderr)
        return 2

    try:
        evidence = build(args)
    except Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3

    print(json.dumps(evidence, indent=2, default=str))
    if evidence.get("strict_failed"):
        return 5
    return 0 if evidence.get("ok") else 4


if __name__ == "__main__":
    sys.exit(main())
