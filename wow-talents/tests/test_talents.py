#!/usr/bin/env python3
"""test_talents.py — the module's contract test.

Three parts, and the third is why the file exists:

  committed   the committed document validates, holds nine classes, 27 trees and
              the client's 51 points at 60, and every score prints a tier and a
              basis
  synthetic   a hand-built table set with known answers: class from the mask,
              unlock points from the tier gate, a linear per-rank score, a
              rank-1-only fact, an active ability that is not scored
  planted     one defect per validation rule, each of which must turn the build
              red by the rule's own name

Run: python3 wow-talents/tests/test_talents.py
Exit 0 clean, 1 any failure.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

import build  # noqa: E402

DOCUMENT = ROOT / "data" / "talents-1.60.1.71139.json"


def fail(case, detail):
    print(f"FAIL {case}: {detail}")
    return 1


def passed(case, detail):
    print(f"PASS {case}: {detail}")
    return 0


# ---------------------------------------------------------------- synthetic

def fixture():
    """Nine classes, one tree each, with three talents that test the rules."""
    classes = [{"ID": str(index + 1), "Name_lang": name}
               for index, name in enumerate(build.CLASS_BITS)]
    tabs, talents, spells, effects, names = [], [], [], [], []
    for index, name in enumerate(build.CLASS_BITS):
        tab_id = str(100 + index)
        if name not in build.FOREVER_CLASSES:
            continue
        tabs.append({"ID": tab_id, "Name_lang": name, "ClassMask": str(1 << index),
                     "OrderIndex": "0"})
        spell_id = str(2000 + index)
        talents.append(talent_row(str(1000 + index), tab_id, spell_id))
        spells.append({"ID": spell_id, "NameSubtext_lang": "",
                       "Description_lang": "Increases your spell damage by $s1%.",
                       "AuraDescription_lang": ""})
        names.append({"ID": spell_id, "Name_lang": f"{name} stub"})
        effects.append(effect_row(spell_id, "1"))
    warrior = "100"
    # A five-rank passive whose ranks scale proportionally: 2% a point.
    ranks = []
    for rank in range(1, 6):
        spell_id = str(3000 + rank)
        ranks.append(spell_id)
        spells.append({"ID": spell_id, "NameSubtext_lang": "",
                       "Description_lang": "Increases your damage by $s1%."
                       if rank == 1 else "",
                       "AuraDescription_lang": ""})
        effects.append(effect_row(spell_id, str(2 * rank)))
    talents.append(talent_row("2000", warrior, ranks[0], ranks=ranks))
    # A five-rank passive with one stored rank and no rank spells 2..5.
    spells.append({"ID": "4000", "NameSubtext_lang": "",
                   "Description_lang": "Reduces the mana cost of your spells by $s1%.",
                   "AuraDescription_lang": ""})
    effects.append(effect_row("4000", "-2"))
    talents.append(talent_row("2001", warrior, "4000", ranks=["4000"]))
    # A single-rank active ability: a non-aura effect is not an uplift.
    spells.append({"ID": "5000", "NameSubtext_lang": "",
                   "Description_lang": "Causes $s1 damage.", "AuraDescription_lang": ""})
    effects.append(effect_row("5000", "50", effect="2"))
    talents.append(talent_row("2002", warrior, "5000", ranks=["5000"]))
    # A conditional description names the same slot twice: one effect, not two.
    conditional = []
    for rank in range(1, 3):
        spell_id = str(6000 + rank)
        conditional.append(spell_id)
        spells.append({"ID": spell_id, "NameSubtext_lang": "",
                       "Description_lang": ("Increases all damage you deal by $s1%. "
                                            "Increases the damage you deal with physical "
                                            "attacks by $s1%.") if rank == 1 else "",
                       "AuraDescription_lang": ""})
        effects.append(effect_row(spell_id, str(3 * rank)))
    talents.append(talent_row("2003", warrior, conditional[0], ranks=conditional))
    # Two effects in one unit: the tree counts the talent once, not its rows.
    dual = []
    for rank in (1, 2):
        spell_id = str(7000 + rank)
        dual.append(spell_id)
        spells.append({"ID": spell_id, "NameSubtext_lang": "",
                       "Description_lang": ("Increases your damage by $s1% and your "
                                            "critical strike chance by $s2%.")
                       if rank == 1 else "",
                       "AuraDescription_lang": ""})
        effects.append(effect_row(spell_id, str(2 * rank), slot="0"))
        effects.append(effect_row(spell_id, str(1 * rank), slot="1"))
    talents.append(talent_row("2004", warrior, dual[0], ranks=dual))
    points = [{"ID": str(level), "NumberOfTalents": str(max(0, level - 9))}
              for level in range(1, 61)]
    return {"Talent": talents, "TalentTab": tabs, "ChrClasses": classes,
            "NumTalentsAtLevel": points, "Spell": spells, "SpellEffect": effects,
            "SpellName": names}


def talent_row(talent_id, tab_id, spell_id, ranks=None, tier="0", column="0"):
    ranks = ranks or [spell_id]
    row = {"ID": talent_id, "Description_lang": "", "TierID": tier, "Flags": "0",
           "ColumnIndex": column, "TabID": tab_id, "ClassID": "0", "SpecID": "0",
           "SpellID": "0", "OverridesSpellID": "0", "RequiredSpellID": "0",
           "CategoryMask_0": "0", "CategoryMask_1": "0"}
    for index in range(9):
        row[f"SpellRank_{index}"] = ranks[index] if index < len(ranks) else "0"
    for index in range(3):
        row[f"PrereqTalent_{index}"] = "0"
        row[f"PrereqRank_{index}"] = "0"
    return row


def effect_row(spell_id, base, effect="6", aura="108", slot="0"):
    return {"ID": spell_id, "SpellID": spell_id, "DifficultyID": "0",
            "EffectIndex": slot, "Effect": effect, "EffectAura": aura,
            "EffectBasePointsF": base, "EffectRealPointsPerLevel": "0",
            "Coefficient": "0", "EffectMiscValue_0": "0"}


def synthetic_document():
    return build.build_document(fixture(), "1.60.1.71139",
                                {table: {"rows": 1, "sha256": "0" * 64}
                                 for table in build.TABLES})


def talent(document, talent_id):
    for entry in document["classes"]:
        for tab in entry["tabs"]:
            for row in tab["talents"]:
                if row["id"] == talent_id:
                    return row
    raise AssertionError(f"talent {talent_id} missing")


def check_committed():
    failures = 0
    document = json.loads(DOCUMENT.read_text(encoding="utf-8"))
    try:
        build.validate(document)
    except build.ContractError as error:
        return fail("committed", f"{error.rule}: {error.detail}")
    failures += passed("committed", "the document validates")
    count = sum(len(tab["talents"]) for entry in document["classes"] for tab in entry["tabs"])
    expected = (9, 27, 432)
    got = (len(document["classes"]),
           sum(len(entry["tabs"]) for entry in document["classes"]), count)
    if got != expected:
        failures += fail("committed", f"{got} classes/trees/talents, expected {expected}")
    else:
        failures += passed("committed", f"{got[0]} classes, {got[1]} trees, {got[2]} talents")
    scored = [row for entry in document["classes"] for tab in entry["tabs"]
              for row in tab["talents"] if row["score"]]
    for row in scored:
        if not row["score"].get("basis") or row["score"].get("tier") not in build.TIER_NAMES:
            failures += fail("committed", f"talent {row['id']} prints a score with no basis or tier")
            break
    else:
        failures += passed("committed", f"{len(scored)} scored talents carry a basis and a tier")
    facts = [row for entry in document["classes"] for tab in entry["tabs"]
             for row in tab["talents"] if row["client_value"]]
    if not facts:
        failures += fail("committed", "no talent carries the client's stored magnitude")
    else:
        failures += passed("committed", f"{len(facts)} talents carry the client's stored magnitude")
    return failures


def check_synthetic():
    failures = 0
    document = synthetic_document()
    names = [entry["name"] for entry in document["classes"]]
    if names != list(build.FOREVER_CLASSES):
        failures += fail("synthetic", f"classes are {names}, not the nine")
    else:
        failures += passed("synthetic", "nine classes, named from ClassMask")
    linear = talent(document, 2000)
    if linear["score"] is None or linear["score"]["per_point"] != 2.0 \
            or linear["score"]["fit"] != "linear":
        failures += fail("synthetic", f"the 2/4/6/8/10 talent scored {linear['score']}")
    else:
        failures += passed("synthetic", "a proportional rank list scores 2 percent a point")
    stored = talent(document, 2001)
    if stored["score"] is not None or stored["client_value"]["value"] != -2.0:
        failures += fail("synthetic", f"a rank-1-only talent printed a score: {stored['score']}")
    else:
        failures += passed("synthetic", "a rank-1-only talent keeps a fact and prints no score")
    ability = talent(document, 2002)
    if ability["score"] is not None or "active ability" not in ability["verdict"]:
        failures += fail("synthetic", f"an active ability was scored: {ability['verdict']}")
    else:
        failures += passed("synthetic", "an active ability is not scored as an uplift")
    tabs = [tab for entry in document["classes"] for tab in entry["tabs"]]
    conditional = talent(document, 2003)
    if conditional["score"] is None or len(conditional["score"]["contributions"]) != 1:
        failures += fail("synthetic", "a conditional description bound one slot twice")
    else:
        failures += passed("synthetic", "a conditional description binds its slot once")
    warrior_tab = next(tab for entry in document["classes"] if entry["name"] == "Warrior"
                       for tab in entry["tabs"])
    dual = talent(document, 2004)
    distinct = {row["id"] for row in warrior_tab["talents"] if row["score"] and any(
        row2["outcome"] == "damage" and row2["unit"] == "percent"
        for row2 in row["score"]["contributions"])}
    damage_bucket = next((bucket for bucket in warrior_tab["rollup"]
                          if bucket["outcome"] == "damage"), None)
    if dual["score"] is None or len(dual["score"]["contributions"]) != 2:
        failures += fail("synthetic", f"a two-effect talent scored {dual['score']}")
    elif damage_bucket is None or int(damage_bucket["talents"]) != len(distinct):
        failures += fail("synthetic",
                         f"a two-effect talent was counted {damage_bucket} for "
                         f"{len(distinct)} damage talents")
    else:
        failures += passed("synthetic", "a two-effect talent counts once in its tree")
    summed = [bucket for tab in tabs for bucket in tab["rollup"] if "per_point" in bucket]
    counted = [bucket for tab in tabs for bucket in tab["rollup"] if bucket.get("talents")]
    if summed:
        failures += fail("synthetic", f"a tree rollup carried a summed number: {summed[0]}")
    elif not counted or any(int(bucket["talents"]) < 1 for bucket in counted):
        failures += fail("synthetic", "a tree rollup counted no talent")
    else:
        failures += passed("synthetic", f"{len(counted)} tree rollup rows count talents and sum nothing")
    return failures


def check_planted():
    """One defect per rule; each must raise that rule's name."""
    failures = 0
    cases = []

    tables = fixture()
    for row in tables["NumTalentsAtLevel"]:
        if row["ID"] == "60":
            row["NumberOfTalents"] = "50"
    cases.append(("points-table", tables, None))

    tables = fixture()
    tables["Talent"][0]["TierID"] = "7"
    cases.append(("tier-gap", tables, None))

    tables = fixture()
    tables["TalentTab"][0]["ClassMask"] = "3"
    cases.append(("class-mask", tables, None))

    tables = fixture()
    tables["TalentTab"].append({"ID": "999", "Name_lang": "Empty", "ClassMask": "1",
                                "OrderIndex": "9"})
    cases.append(("orphan-tab", tables, None))

    tables = fixture()
    for row in tables["Talent"]:
        if row["ID"] == "2000":
            row["PrereqTalent_0"] = "1001"   # a talent in another tree
            row["PrereqRank_0"] = "1"
    cases.append(("unlock-order", tables, None))

    tables = fixture()
    for row in tables["Talent"]:
        if row["ID"] == "2000":
            for index in range(9):
                row[f"SpellRank_{index}"] = "0"
    cases.append(("rank-gap", tables, None))

    for rule, tables, _ in cases:
        try:
            build.build_document(tables, "1.60.1.71139",
                                 {table: {"rows": 1, "sha256": "0" * 64}
                                  for table in build.TABLES})
        except build.ContractError as error:
            if error.rule == rule:
                failures += passed(f"planted {rule}", "the build refused by name")
            else:
                failures += fail(f"planted {rule}", f"refused as {error.rule!r} instead")
        else:
            failures += fail(f"planted {rule}", "the build accepted the defect")

    document = synthetic_document()
    document["classes"][0]["tabs"][0]["talents"][0]["score"] = {
        "outcome": "damage", "unit": "percent", "per_point": 1.0,
        "fit": "linear", "basis": "planted", "tier": "measured",
        "contributions": []}
    try:
        build.validate(document)
    except build.ContractError as error:
        if error.rule == "score-tier":
            failures += passed("planted score-tier", "an unknown tier was refused")
        else:
            failures += fail("planted score-tier", f"refused as {error.rule!r}")
    else:
        failures += fail("planted score-tier", "an unknown tier was accepted")

    document = synthetic_document()
    document["classes"][0]["tabs"][0]["rollup"][0]["per_point"] = 2.0
    try:
        build.validate(document)
    except build.ContractError as error:
        if error.rule == "rollup-total":
            failures += passed("planted rollup-total", "a summed tree number was refused")
        else:
            failures += fail("planted rollup-total", f"refused as {error.rule!r}")
    else:
        failures += fail("planted rollup-total", "a summed tree number was accepted")
    return failures


def main():
    failures = check_committed() + check_synthetic() + check_planted()
    if failures:
        print(f"FAIL — {failures} case(s)")
        return 1
    print("PASS — committed, synthetic and planted cases all agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
