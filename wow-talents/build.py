#!/usr/bin/env python3
"""build.py — the talent trees as facts, scores and verdicts.

The input is a directory of client tables exported at one build:

    forge gamedata export --wow wow-client --defs <WoWDBDefs> --table Talent ...
    (Talent, TalentTab, ChrClasses, NumTalentsAtLevel, Spell, SpellEffect, SpellName)

Nothing here fetches, reads a clock or calls a model. A document built from the
same CSVs tomorrow is byte-identical.

The output is `data/talents-<build>.json`, one per build, and `data/talents.json`,
the document the site draws. The layers are kept apart on purpose:

  fact    tree, tier, column, ranks, prerequisites and rank text, all from the
          client. A fact never prints a score.
  score   a per-point uplift from the client's own effect fields, with the unit
          bound by the description's own `$s1%`-style placeholder. It always
          prints its basis and one of the five evidence tiers in TIERS.
  verdict one sentence per talent and per tree, with the tier that produced it.

The fifth tier is new here and lower than the four the interview named: the
client's effect fields are not a measurement. No combat sample, no simulator
run and no parse backs a number in this document, so it says `model,
uncalibrated` rather than borrowing a higher tier's name.

Usage:
  python3 wow-talents/build.py --tables <exports> --build 1.60.1.71139
  python3 wow-talents/build.py --document          # assemble data/talents.json
  python3 wow-talents/build.py --check             # rebuild from cache, compare bytes
  python3 wow-talents/build.py --validate          # the committed document only

Exit codes: 0 clean, 1 a contract failure, 2 usage.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BUILD_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")

# ------------------------------------------------------------------ vocabulary

TIERS = (
    ("combat samples recorded by the addon on Forever at any level", False),
    ("wowsims/forever at 60, audited against real Forever logs", False),
    ("Warcraft Logs Classic Era parses (mechanics reference only)", False),
    ("cited 1.12 theorycraft, never used to score a Forever talent", False),
    ("model, uncalibrated", True),
)
TIER_NAMES = tuple(name for name, _used in TIERS)
SCORE_TIER = TIER_NAMES[-1]

# The outcome a description's own words put a number against. First match wins;
# mitigation sits above damage because "reduces the damage taken" is not damage.
OUTCOMES = (
    ("mana spend", ("mana cost", "rage cost", "energy cost", "mana", "rage", "energy")),
    ("healing", ("heal",)),
    ("mitigation", ("armor", "resist", "dodge", "parry", "block", "shield",
                    "damage taken", "reduce damage", "reduces damage")),
    ("effective health", ("stamina", "maximum health", "total health", "health")),
    ("damage", ("damage", "critical strike", "chance to hit", "hit chance",
                "attack power", "spell power", "weapon skill", "defense skill")),
)
# A healing debuff is not a healing uplift: the words are the same and the
# direction is not. These are read as utility instead.
DEBUFF = ("reduced", "reduces", "reducing")
UNITS = ("percent", "damage", "healing", "health", "armor", "mana", "rage",
         "energy", "yards", "sec", "second")
# Units a tree may total. Mixing a percentage with a flat number is not a
# sum, so the rollup keeps one line per (outcome, unit) and never adds them.
ROLLUP_UNITS = ("percent", "damage", "healing", "health", "armor", "mana",
                "rage", "energy")
PLACEHOLDER = re.compile(r"\$([sm])(\d)", re.I)
NEXT_WORD = re.compile(r"\s*([A-Za-z]+)")
CLASS_BITS = ("Warrior", "Paladin", "Hunter", "Rogue", "Priest", "Death Knight",
              "Shaman", "Mage", "Warlock", "Monk", "Druid")
FOREVER_CLASSES = tuple(name for name in CLASS_BITS
                        if name not in ("Death Knight", "Monk"))
RANK_KEYS = tuple(f"SpellRank_{index}" for index in range(9))


class ContractError(Exception):
    """A refusal that names its rule, because an unnamed failure is a mystery."""

    def __init__(self, rule: str, detail: str):
        super().__init__(f"{rule}: {detail}")
        self.rule = rule
        self.detail = detail


# ------------------------------------------------------------------ input

def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise ContractError("input-table", f"{path.name} is not in the export directory")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


TABLES = ("Talent", "TalentTab", "ChrClasses", "NumTalentsAtLevel", "Spell",
          "SpellEffect", "SpellName")


def load_tables(directory: Path) -> dict[str, list[dict[str, str]]]:
    return {name: read_csv(directory / f"{name}.csv") for name in TABLES}


def provenance(directory: Path, tables: dict[str, list[dict[str, str]]]) -> dict:
    return {
        name: {"rows": len(rows), "sha256": sha256(directory / f"{name}.csv")}
        for name, rows in sorted(tables.items())
    }


# ------------------------------------------------------------------ facts

def class_for_mask(mask: int, classes: list[dict[str, str]]) -> str:
    """The client's own class name for a one-bit ClassMask.

    ChrClasses IDs are 1-based and the mask bit is `ID - 1`: Warrior is 1 and
    bit 0. A mask that names no single class is a refusal, not a guess.
    """
    hits = [row["Name_lang"] for row in classes
            if mask == 1 << (int(row["ID"]) - 1)]
    if len(hits) != 1:
        raise ContractError("class-mask", f"ClassMask {mask} names {len(hits)} classes")
    return hits[0]


def outcome_for(description: str) -> str:
    text = description.casefold()
    for outcome, needles in OUTCOMES:
        if any(needle in text for needle in needles):
            if outcome == "healing" and any(verb in text for verb in DEBUFF):
                return "utility"
            return outcome
    return "utility"


def unit_after(description: str, end: int) -> str:
    tail = description[end:end + 16]
    if tail.lstrip().startswith("%"):
        return "percent"
    match = NEXT_WORD.match(tail)
    if match and match.group(1).casefold() in UNITS:
        return match.group(1).casefold()
    return "unspecified"


def effects_by_slot(rows: list[dict[str, str]]) -> dict[int, dict[str, str]]:
    """One effect per slot at the base difficulty; later difficulties are other modes."""
    slots = {}
    for row in rows:
        if row.get("DifficultyID", "0") != "0":
            continue
        slots[int(row["EffectIndex"])] = row
    return slots


def bindings(description: str, slots: dict[int, dict[str, str]]) -> list[dict]:
    """Bind each `$s1%`-style placeholder to the effect slot it names.

    The client's description is the only place that says what an effect's unit
    is: `$s1%` is a percentage, `$s1 yards` is yards. A placeholder whose slot
    has no effect row, or whose unit the text does not state, is not scored.
    """
    found, seen = [], set()
    for match in PLACEHOLDER.finditer(description or ""):
        slot = int(match.group(2)) - 1
        effect = slots.get(slot)
        if effect is None:
            continue
        unit = unit_after(description, match.end())
        if unit == "unspecified":
            continue
        # A conditional description repeats `$s1` in each branch ("all damage" /
        # "physical attacks in all forms"). Those are alternatives, not two
        # effects, so the slot is bound once.
        if slot in seen:
            continue
        seen.add(slot)
        found.append({
            "placeholder": match.group(0),
            "slot": slot,
            "effect": int(effect["Effect"]),
            "aura": int(effect["EffectAura"]),
            "misc": int(effect["EffectMiscValue_0"] or 0),
            "base": float(effect["EffectBasePointsF"]),
            "per_level": float(effect["EffectRealPointsPerLevel"]),
            "coefficient": float(effect["Coefficient"]),
            "unit": unit,
        })
    return found


def rank_slope(values: list[float]) -> tuple[float, str]:
    """The per-rank slope, and whether the client's ranks follow a line.

    Rank values are proportional to the rank number, not merely affine: a
    6-yard rank 1 that becomes 50 yards at rank 2 is a unit change or a data
    quirk, not 22 yards a rank. The slope is the last value over its rank, and
    every rank has to sit on that line within one percent. A rank that does not
    is reported as `irregular` and never divided into a tidy number.
    """
    points = [(index + 1, value) for index, value in enumerate(values) if value]
    if not points:
        return 0.0, "no value"
    if len(points) == 1:
        rank, value = points[0]
        return round(value / rank, 4), "single rank"
    last_rank, last = points[-1]
    slope = last / last_rank
    for rank, value in points:
        expected = slope * rank
        if abs(value - expected) > 0.01 * max(1.0, abs(expected)):
            return round(slope, 4), "irregular"
    return round(slope, 4), "linear"


def clause_for(description: str, position: int) -> str:
    """The sentence up to the placeholder, never across a full stop.

    A talent's second effect is a different outcome from its first, and both
    live in one sentence separated by " and " — splitting there would read
    Convection's "Lightning Bolt, and Chain Lightning spells" as a clause of
    its own. The sentence is the smallest unit this classifier trusts.
    """
    start = description.rfind(". ", 0, position)
    start = 0 if start < 0 else start + 2
    return description[start:position]


def score_talent(talent: dict[str, str], spells: dict[str, dict], effects: dict[str, list],
                 names: dict[str, dict]) -> dict:
    ranks = []
    for key in RANK_KEYS:
        value = talent[key]
        if value and value != "0":
            ranks.append(value)
    if not ranks:
        raise ContractError("rank-gap", f"talent {talent['ID']} has no rank spell")
    descriptions = [(spells.get(spell_id) or {}).get("Description_lang") or ""
                    for spell_id in ranks]
    text = next((entry for entry in descriptions if entry.strip()), "")
    if not text:
        return {
            "client_value": None,
            "score": None,
            "verdict": (f"{talent_name(talent, names, spells)}: the client carries no "
                        f"description for this talent, so it is fact-only; no score "
                        f"is printed."),
        }
    slots_by_rank = [effects_by_slot(effects.get(spell_id, [])) for spell_id in ranks]
    source_index = next((index for index, description in enumerate(descriptions)
                         if bindings(description, slots_by_rank[index])), None)
    if source_index is None:
        return {
            "client_value": None,
            "score": None,
            "verdict": (f"{talent_name(talent, names, spells)}: the client's description "
                        f"binds no placeholder to a stated unit, so this talent is "
                        f"fact-only; no score is printed."),
        }
    description = descriptions[source_index]
    contributions = []
    for bound in sorted(bindings(description, slots_by_rank[source_index]),
                        key=lambda row: row["slot"]):
        position = description.find(bound["placeholder"])
        outcome = outcome_for(clause_for(description, position))
        values = [None if rank_slots.get(bound["slot"]) is None
                  else float(rank_slots[bound["slot"]]["EffectBasePointsF"])
                  for rank_slots in slots_by_rank]
        present = [index + 1 for index, value in enumerate(values) if value is not None]
        if all(value is None or value == 0 for value in values):
            continue
        if len(ranks) == 1:
            slope, fit = (values[0] if values[0] is not None else 0.0), "single rank"
        elif len(present) == len(ranks):
            slope, fit = rank_slope([float(value) for value in values])
            if fit == "single rank" and len(ranks) > 1:
                fit = "one non-zero rank"
        else:
            slope, fit = None, "rank-1 only"
        basis = (f"effect {bound['effect']} (aura {bound['aura']}, misc {bound['misc']}) "
                 f"holds the {bound['placeholder']} slot of spell {ranks[source_index]} "
                 f"(rank {source_index + 1}); client values "
                 + ", ".join("absent" if value is None else f"{value:g}"
                             for value in values)
                 + f"; unit {bound['unit']}; fit {fit}")
        contributions.append({
            "outcome": outcome,
            "unit": bound["unit"],
            "client_value": values[source_index],
            "per_point": slope,
            "fit": fit,
            "kind": "passive" if bound["effect"] == 6 else "ability",
            "basis": basis,
            "slot": bound["slot"],
            "effect": bound["effect"],
            "aura": bound["aura"],
        })
    if not contributions:
        return {
            "client_value": None,
            "score": None,
            "verdict": (f"{talent_name(talent, names, spells)}: the client's description "
                        f"binds no placeholder to a non-zero effect, so this talent is "
                        f"fact-only; no score is printed."),
        }
    primary = contributions[0]
    passives = [row for row in contributions if row["kind"] == "passive"]
    scored = [row for row in passives
              if row["per_point"] is not None and len(ranks) > 1 and row["fit"] == "linear"]
    name = talent_name(talent, names, spells)
    if not passives:
        verdict = (f"{name}: an active ability (effect {primary['effect']}, "
                   f"{primary['client_value']:g} {primary['unit']}), not a passive "
                   f"talent point; no uplift is printed. Tier: facts only. "
                   f"Basis: {primary['basis']}.")
        return {"client_value": value_fact(primary, len(ranks)),
                "score": None, "verdict": verdict}
    primary = passives[0]
    if len(ranks) == 1:
        verdict = (f"{name}: a one-point talent; the client stores "
                   f"{primary['client_value']:g} {primary['unit']} for "
                   f"{primary['outcome']}. One point buys the effect, so there is no "
                   f"per-point uplift to divide. Tier: facts only. Basis: "
                   f"{primary['basis']}.")
        return {"client_value": value_fact(primary, len(ranks)),
                "score": None, "verdict": verdict}
    if not scored:
        verdict = (f"{name}: the client stores {primary['client_value']:g} "
                   f"{primary['unit']} for {primary['outcome']} on rank 1; its "
                   f"per-rank values are {'not linear' if primary['fit'] == 'irregular' else 'not in the client'} "
                   f"({primary['fit']}), so no per-point score is printed. "
                   f"Tier: facts only. Basis: {primary['basis']}.")
        return {"client_value": value_fact(primary, len(ranks)),
                "score": None, "verdict": verdict}
    primary = scored[0]
    sign = "+" if primary["per_point"] >= 0 else ""
    verdict = (f"{name}: {sign}{primary['per_point']:g} {primary['unit']} "
               f"{primary['outcome']} per point at rank {len(ranks)}. "
               f"Basis: {primary['basis']}. Tier: {SCORE_TIER}.")
    score = {"outcome": primary["outcome"], "unit": primary["unit"],
             "per_point": primary["per_point"], "fit": primary["fit"],
             "basis": primary["basis"], "tier": SCORE_TIER,
             "contributions": scored}
    return {"client_value": value_fact(primary, len(ranks)), "score": score,
            "verdict": verdict}


def talent_name(talent: dict[str, str], names: dict[str, dict], spells: dict[str, dict]) -> str:
    for key in RANK_KEYS:
        spell_id = talent[key]
        if spell_id and spell_id != "0":
            name = (names.get(spell_id) or {}).get("Name_lang")
            if name:
                return name
    return f"talent {talent['ID']} (no client name)"


def rank_texts(ranks: list[str], spells: dict[str, dict]) -> list[dict]:
    """The client's own text for ranks above the first.

    The first rank's text is the talent's `description`; repeating it here would
    double the document for nothing. Rank 2 and up carry their own text for 12
    talents and nothing for the rest, which is a fact the page states.
    """
    out = []
    for index, spell_id in enumerate(ranks[1:], start=2):
        text = ((spells.get(spell_id) or {}).get("Description_lang") or "").strip()
        if text:
            out.append({"rank": index, "spell": int(spell_id), "text": text})
    return out


def value_fact(row: dict, ranks: int = 1) -> dict:
    """The client's stored magnitude, without the verdict it also feeds.

    A multi-rank talent whose ranks 2..n carry no effect row leaves one value
    that may be rank 1's or the maximum; the tables do not say which, so the
    fact says so instead of presenting it as rank 1's number alone.
    """
    note = ("one stored effect row; it may be rank 1's value or the maximum, and "
            "the tables do not say which, so it is not divided") if ranks > 1 else ""
    return {"value": row["client_value"], "unit": row["unit"],
            "outcome": row["outcome"], "effect": row["effect"],
            "aura": row["aura"], "slot": row["slot"], "fit": row["fit"],
            "basis": row["basis"], "note": note, "tier": "facts only"}


def unlock_points(talent: dict[str, str], by_id: dict[str, dict[str, str]],
                  depth: int = 0) -> int:
    """The points in the tree a character must have spent to open this talent.

    Tier N opens after 5N points in the tree. A prerequisite must have its
    ranks, and its own availability is a floor too. The minimum is the
    largest of those floors, not their sum: the points are spent once.
    """
    if depth > 8:
        raise ContractError("unlock-order", f"prerequisite chain from {talent['ID']} is cyclic")
    floors = [int(talent["TierID"]) * 5]
    required = 0
    for index in range(3):
        prereq_id = talent[f"PrereqTalent_{index}"]
        if not prereq_id or prereq_id == "0":
            continue
        prereq = by_id.get(prereq_id)
        if prereq is None:
            raise ContractError("unlock-order",
                                f"talent {talent['ID']} needs unknown talent {prereq_id}")
        if prereq["TabID"] != talent["TabID"]:
            raise ContractError("unlock-order",
                                f"talent {talent['ID']} needs {prereq_id} from another tree")
        if int(prereq["TierID"]) > int(talent["TierID"]):
            raise ContractError("unlock-order",
                                f"talent {talent['ID']} sits above its prereq {prereq_id}")
        rank = int(talent[f"PrereqRank_{index}"] or 0)
        required += rank
        floors.append(unlock_points(prereq, by_id, depth + 1))
    floors.append(required)
    return max(floors)


# ------------------------------------------------------------------ document

def build_document(tables: dict[str, list[dict[str, str]]], build: str,
                   sources: dict) -> dict:
    talents = tables["Talent"]
    tabs = {row["ID"]: row for row in tables["TalentTab"]}
    classes = tables["ChrClasses"]
    spells = {row["ID"]: row for row in tables["Spell"]}
    names = {row["ID"]: row for row in tables["SpellName"]}
    effects: dict[str, list[dict[str, str]]] = {}
    for row in tables["SpellEffect"]:
        effects.setdefault(row["SpellID"], []).append(row)
    by_id = {row["ID"]: row for row in talents}

    points = []
    for row in sorted(tables["NumTalentsAtLevel"], key=lambda item: int(item["ID"])):
        level = int(row["ID"])
        if 1 <= level <= 60:
            points.append({"level": level, "points": int(row["NumberOfTalents"])})

    class_rows: dict[str, dict] = {}
    class_tabs: dict[str, list[str]] = {}
    tab_rows: dict[str, list[dict[str, str]]] = {}
    for talent in talents:
        tab = tabs.get(talent["TabID"])
        if tab is None:
            raise ContractError("orphan-tab",
                                f"talent {talent['ID']} names tab {talent['TabID']}")
        name = class_for_mask(int(tab["ClassMask"]), classes)
        class_rows.setdefault(name, {"name": name, "mask": int(tab["ClassMask"])})
        class_tabs.setdefault(name, [])
        if talent["TabID"] not in class_tabs[name]:
            class_tabs[name].append(talent["TabID"])
        tab_rows.setdefault(talent["TabID"], []).append(talent)
    for tab_id in tabs:
        if tab_id not in tab_rows:
            raise ContractError("orphan-tab", f"tab {tab_id} holds no talents")

    for talent in talents:
        if not 0 <= int(talent["TierID"]) <= 6:
            raise ContractError("tier-gap", f"talent {talent['ID']} has tier {talent['TierID']}")

    order = {name: index for index, name in enumerate(CLASS_BITS)}
    document_classes = []
    for name, entry in sorted(class_rows.items(), key=lambda item: order.get(item[0], 99)):
        document_tabs = []
        for tab_id in sorted(class_tabs[name],
                             key=lambda value: (int(tabs[value]["OrderIndex"]),
                                                int(value))):
            tab = tabs[tab_id]
            tab_talents = tab_rows.get(tab_id) or []
            if not tab_talents:
                raise ContractError("orphan-tab", f"tab {tab_id} holds no talents")
            scores, scored = [], 0
            rows = []
            totals: dict[tuple[str, str], dict] = {}
            for talent in sorted(tab_talents,
                                 key=lambda row: (int(row["TierID"]), int(row["ColumnIndex"]),
                                                  int(row["ID"]))):
                ranks = [talent[key] for key in RANK_KEYS
                         if talent[key] and talent[key] != "0"]
                evaluated = score_talent(talent, spells, effects, names)
                score = evaluated["score"]
                if score:
                    scored += 1
                    # One talent counts once per (outcome, unit), even when two
                    # of its effects share a unit: the count is talents, not
                    # effect rows.
                    keys = sorted({(contribution["outcome"], contribution["unit"])
                                   for contribution in score["contributions"]})
                    for key in keys:
                        bucket = totals.setdefault(key, {"outcome": key[0], "unit": key[1],
                                                         "talents": 0})
                        bucket["talents"] += 1
                rows.append({
                    "id": int(talent["ID"]),
                    "name": talent_name(talent, names, spells),
                    "tier": int(talent["TierID"]),
                    "column": int(talent["ColumnIndex"]),
                    "ranks": len(ranks),
                    "spells": [int(spell) for spell in ranks],
                    "prereqs": [{"talent": int(talent[f"PrereqTalent_{index}"]),
                                 "rank": int(talent[f"PrereqRank_{index}"] or 0)}
                                for index in range(3)
                                if talent[f"PrereqTalent_{index}"] not in ("", "0")],
                    "unlock_points": unlock_points(talent, by_id),
                    "description": (spells.get(ranks[0]) or {}).get("Description_lang") or "",
                    "rank_texts": rank_texts(ranks, spells),
                    "score": score,
                    "client_value": evaluated["client_value"],
                    "verdict": evaluated["verdict"],
                    "tier_evidence": score["tier"] if score else "facts only",
                })
                scores.append(rows[-1])
            rollup = []
            for _, bucket in sorted(totals.items()):
                if bucket["unit"] not in ROLLUP_UNITS:
                    continue
                rollup.append({
                    "outcome": str(bucket["outcome"]),
                    "unit": str(bucket["unit"]),
                    "talents": int(bucket["talents"]),
                    "tier": SCORE_TIER,
                })
            document_tabs.append({
                "id": int(tab_id),
                "name": tab["Name_lang"],
                "order": int(tab["OrderIndex"]),
                "talents": rows,
                "rollup": rollup,
                "verdict": tree_verdict(name, tab["Name_lang"], rows, scored, rollup),
            })
        document_classes.append({"name": name, "mask": entry["mask"],
                                 "tabs": document_tabs})

    document = {
        "kind": "talents",
        "schema": "notthott-talents/1",
        "build": build,
        "product": "wowf",
        "source": {"tool": "forge gamedata export", "tables": sources},
        "tiers": [{"rank": index + 1, "tier": name, "used_in_this_build": used}
                  for index, (name, used) in enumerate(TIERS)],
        "points_at_level": points,
        "classes": document_classes,
    }
    validate(document)
    return document


def tree_verdict(class_name: str, tab_name: str, rows: list[dict], scored: int,
                 rollup: list[dict]) -> str:
    """What the tree's scored talents state, counted — never a summed uplift.

    Two talents' percentages are percentages of different effects (Overpower's
    crit chance, Battle Shout's attack power), so adding them produces a number
    that means nothing. A tree uplift needs the simulator; until one backs it,
    the tree line states coverage and refuses the total.
    """
    if not rollup:
        return (f"{class_name} {tab_name}: {scored} of {len(rows)} talents carry the "
                f"client's own rank scaling, and none states a unit this tree can "
                f"count; the tree is facts only.")
    counts = "; ".join(f"{bucket['talents']} read as {bucket['outcome']} in "
                       f"{bucket['unit']}" for bucket in rollup)
    return (f"{class_name} {tab_name}: {scored} of {len(rows)} talents carry the "
            f"client's own rank scaling — {counts}. No tree total is printed: those "
            f"are percentages of different effects and do not add to a dps figure. "
            f"Tier: {SCORE_TIER}, per talent.")


# ------------------------------------------------------------------ validation

def validate(document: dict) -> None:
    if document.get("kind") != "talents" or document.get("schema") != "notthott-talents/1":
        raise ContractError("doc-identity", "kind/schema is not the talents document")
    build = str(document.get("build") or "")
    if not BUILD_RE.match(build):
        raise ContractError("doc-identity", f"build {build!r} is not a version tuple")
    source = (document.get("source") or {}).get("tables") or {}
    for table in TABLES:
        entry = source.get(table) or {}
        if not entry.get("sha256") or not isinstance(entry.get("rows"), int):
            raise ContractError("build-provenance", f"{table} has no sha256 and row count")
    points = {row["level"]: row["points"] for row in document.get("points_at_level") or []}
    if points.get(60) != 51:
        raise ContractError("points-table",
                            f"level 60 grants {points.get(60)!r} points, the client says 51")
    levels = sorted(points)
    if levels != list(range(1, 61)):
        raise ContractError("points-table", "the points table is not levels 1-60")
    if any(points[level] > points[level + 1] for level in levels[:-1]):
        raise ContractError("points-table", "the points table falls with level")
    tiers = {row["tier"] for row in document.get("tiers") or []}
    if tiers != set(TIER_NAMES):
        raise ContractError("score-tier", "the tier vocabulary is not the five declared tiers")
    seen_classes = set()
    for entry in document.get("classes") or []:
        seen_classes.add(entry["name"])
        if not entry.get("tabs"):
            raise ContractError("orphan-tab", f"class {entry['name']} has no tabs")
        masks = {1 << CLASS_BITS.index(entry["name"])} if entry["name"] in CLASS_BITS else set()
        if entry["mask"] not in masks:
            raise ContractError("class-mask",
                                f"class {entry['name']} carries mask {entry['mask']}")
        for tab in entry["tabs"]:
            if not tab.get("talents"):
                raise ContractError("orphan-tab", f"tab {tab['id']} holds no talents")
            ids = [row["id"] for row in tab["talents"]]
            if len(ids) != len(set(ids)):
                raise ContractError("duplicate-talent", f"tab {tab['id']} repeats a talent")
            for row in tab["talents"]:
                if not 0 <= row["tier"] <= 6:
                    raise ContractError("tier-gap", f"talent {row['id']} has tier {row['tier']}")
                if row["ranks"] < 1 or row["ranks"] > len(RANK_KEYS):
                    raise ContractError("rank-gap", f"talent {row['id']} has {row['ranks']} ranks")
                if row["unlock_points"] < row["tier"] * 5:
                    raise ContractError("unlock-order",
                                        f"talent {row['id']} opens before its tier gate")
                score = row.get("score")
                if score is not None:
                    if score.get("tier") not in TIER_NAMES:
                        raise ContractError("score-tier",
                                            f"talent {row['id']} carries tier {score.get('tier')!r}")
                    if not score.get("basis"):
                        raise ContractError("score-tier",
                                            f"talent {row['id']} prints a score with no basis")
            for bucket in tab.get("rollup") or []:
                if bucket.get("tier") not in TIER_NAMES:
                    raise ContractError("score-tier",
                                        f"tree {tab['id']} rolls up under tier {bucket.get('tier')!r}")
                if "per_point" in bucket:
                    raise ContractError("rollup-total",
                                        f"tree {tab['id']} rolls up a summed number")
                if int(bucket.get("talents") or 0) < 1:
                    raise ContractError("rollup-total",
                                        f"tree {tab['id']} rolls up no talent")
    if seen_classes != set(FOREVER_CLASSES):
        raise ContractError("class-mask",
                            f"the document holds {sorted(seen_classes)}, not the nine client classes")


# ------------------------------------------------------------------ io

def dump(document: dict) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def write(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(document), encoding="utf-8", newline="")


def latest_document() -> Path | None:
    """The newest committed build document, by version tuple then build id."""
    def key(path: Path) -> tuple:
        parts = path.stem.split("-", 1)[1].split(".")
        return tuple(int(part) for part in parts)
    found = sorted(DATA.glob("talents-*.json"), key=key)
    return found[-1] if found else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build the talent trees document.")
    parser.add_argument("--tables", help="directory of exported CSVs")
    parser.add_argument("--build", default="1.60.1.71139", help="client build the tables came from")
    parser.add_argument("--check", action="store_true",
                        help="rebuild from the cache and compare bytes, or validate the committed file")
    parser.add_argument("--validate", action="store_true", help="validate the committed document")
    args = parser.parse_args(argv)

    if args.validate or (args.check and not args.tables):
        path = latest_document()
        if path is None:
            print("FAIL doc-identity: no data/talents-<build>.json is committed")
            return 1
        document = json.loads(path.read_text(encoding="utf-8"))
        try:
            validate(document)
        except ContractError as error:
            print(f"FAIL {error.rule}: {error.detail}")
            return 1
        if args.check and dump(document).encode("utf-8") != path.read_bytes():
            print(f"FAIL doc-identity: {path.name} is not canonical JSON")
            return 1
        count = sum(len(tab["talents"]) for entry in document["classes"] for tab in entry["tabs"])
        print(f"PASS validate: {path.name} holds {len(document['classes'])} classes, "
              f"{sum(len(entry['tabs']) for entry in document['classes'])} trees, {count} talents")
        return 0

    if not args.tables:
        parser.error("--tables is required unless --validate or --check is used")
    directory = Path(args.tables).resolve()
    try:
        tables = load_tables(directory)
        document = build_document(tables, args.build, provenance(directory, tables))
    except ContractError as error:
        print(f"FAIL {error.rule}: {error.detail}")
        return 1
    path = DATA / f"talents-{args.build}.json"
    write(path, document)
    if args.check:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if dump(cached) != dump(document):
            print(f"FAIL doc-identity: {path.name} changed on a rebuild")
            return 1
    count = sum(len(tab["talents"]) for entry in document["classes"] for tab in entry["tabs"])
    print(f"PASS build: {path.name} holds {len(document['classes'])} classes, "
          f"{sum(len(entry['tabs']) for entry in document['classes'])} trees, {count} talents, "
          f"{document['build']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
