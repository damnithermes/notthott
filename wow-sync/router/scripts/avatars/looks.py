#!/usr/bin/env python3
"""looks.py — the one producer of the comment cast's appearances.

`make_cast.py` already owns the roster's constrained randomness: race, class,
gender, level and gear tier are drawn from fixed pools, seeded
`sha256("moonbrook:cast:<index>")`, and every member publishes that `seed` in
`cast.json`. This script is the *only* other consumer of that seed, and it owns
one thing: which appearance each existing member has. There is no second wheel —
if a look is wrong it is wrong here, in one place, from the client's own tables.

    cast.json (race, gender, class, level, gear, seed)
        -> looks.py            -> character_looks.json
        -> make_cast.py        -> cast.json embeds `look` per member
        -> a renderer          -> draws what the look names

How a choice is made — the game's rule, not an index
----------------------------------------------------
For each customisation slot the member's ChrModel has (a ChrModel is one race
and one sex, so no other race's or sex's options can even appear):

    ChrCustomizationOption(ChrModelID)
      -> ChrCustomizationChoice(ChrCustomizationOptionID)   the individual looks
      -> ChrCustomizationChoice.ChrCustomizationReqID       who may take each one
      -> ChrCustomizationReq                                the gate

A choice is takeable when its *own requirement row* permits this member: the
class mask when `ReqType & 1` (the one flag WoWDBDefs documents), and no
achievement, quest or appearance requirement, because a simulated commenter has
none. This build's rows also carry a second, undocumented `ReqType` bit; it is
recorded in each entry as `req_type` rather than interpreted, because guessing
what it gates is how a look gets invented. Nothing here counts "the Nth option
in the list": the pool is filtered first, then the seed picks from what is
left, ordered by `UiOrderIndex` then id so the same tables always give the same
order.

Armour goes through the same join the item pages use — `ItemModifiedAppearance`
-> `ItemAppearance` -> `ItemDisplayInfoID` — over the real items this build
ships in the slot, inside the class's armour proficiency and legal at the
member's level. Not a dyed garment, and not a hand-written table.

Refusals, not fallbacks
-----------------------
A member the tables cannot resolve gets **no look** and a reason. There is no
default appearance, no hand-written table and no second attempt from another
source: a guessed face is the thing this script exists to prevent.

The characters database, armory output and addon dumps are never read. The cast
is simulated; a real player must never be presented as a commenter.

Run (defaults resolve the repo root and the newest build under client-tables/):

    python3 wow-sync/router/scripts/avatars/looks.py

    --cast    wow-chat/data/comments/cast.json
    --tables  wow-sync/databases/polestar/data/sources/client-tables/<build>/
    --out     wow-chat/data/comments/character_looks.json
              The producer writes the consumer's copy beside `cast.json`, so
              `make_cast.py` reads a file in its own directory and no module
              reaches into another module's `router/`.
    --check   rebuild in memory and compare with --out; exit 1 on drift
    --quiet   print nothing on success
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
TABLES_ROOT = ROOT / "wow-sync/databases/polestar/data/sources/client-tables"
HERE = Path(__file__).resolve().parent

# The appearance half of the client's tables. Each one is read for exactly the
# columns named beside it; a missing table is an error that says which export to
# run, never a reason to carry on with fewer facts.
CUSTOMISATION_TABLES = (
    "ChrCustomizationOption",     # the slots a ChrModel offers
    "ChrCustomizationChoice",     # the looks in each slot
    "ChrCustomizationElement",    # choice -> geoset / material (the renderer's half)
    "ChrCustomizationGeoset",     # GeosetType + GeosetID, i.e. the M2 section
    "ChrCustomizationReq",        # the gate on a choice
    "ChrModel",                   # sex and texture layout per model
    "ChrRaces",                   # race name -> ChrRaces.ID -> ChrModel
)
ITEM_TABLES = ("Item", "ItemSparse", "ItemAppearance", "ItemModifiedAppearance")

# `ReqType & 1` means "the class mask applies" (WoWDBDefs: `&1: Class required`).
# Every other bit in this build's rows is undocumented, so a choice carrying one
# is recorded by its raw `ReqType` rather than guessed at.
REQ_CLASS_BIT = 1
# The `ReqType` values whose requirement this producer can actually evaluate: no
# requirement, the class bit alone, or the class bit with this build's extra flag
# (which every class-gated choice in the export carries). Anything else — bare 2,
# bare 4 — names a gate we cannot read, so it is the last choice, not the first.
EVALUABLE = frozenset({0, 1, 3})

# Forever's nine classes as the client's own ClassMask bits. `ClassMask == -1`
# means "any class". Death knight is bit 5 and is not in this set: a choice gated
# on it (the DK eye glow) is a costume from another game and is refused.
CLASS_BITS = {
    "warrior": 1 << 0, "paladin": 1 << 1, "hunter": 1 << 2, "rogue": 1 << 3,
    "priest": 1 << 4, "shaman": 1 << 6, "mage": 1 << 7, "warlock": 1 << 8,
    "druid": 1 << 10,
}

# `Item.SubclassID` for armour, reported on each picked piece.
SUBCLASS = {1: "cloth", 2: "leather", 3: "mail", 4: "plate"}
# How heavy an armour a class is trained for, and from which level. This is the
# one rule the item tables cannot state for us: `AllowableClass` on a tier piece
# reads 32767 ("any class may wear it") because the token that grants it is
# class-neutral, so a rogue with nothing but that mask would be dressed in plate.
# Proficiency is a class fact of the game, the same kind of documented constant
# `make_cast.py` already keeps for race/class pairing. Below 40 the game has not
# granted mail or plate yet, so the cap drops one step.
PROFICIENCY = {
    "warrior": 4, "paladin": 4, "hunter": 3, "shaman": 3,
    "rogue": 2, "druid": 2, "mage": 1, "priest": 1, "warlock": 1,
}
PROFICIENCY_LEVEL = 40
ROBE_CLASSES = frozenset({"mage", "priest", "warlock"})
CHEST = ("chest", (5,))
ROBE = ("robe", (20,))
SLOTS = (CHEST, ("legs", (7,)), ("feet", (8,)))

# `ChrModel.Sex`: 0 male, 1 female. The client numbers a race's two models
# `2 * (ChrRaces.ID - 1) + 1` for male and `+ 2` for female — checked against
# ChrModel.Sex below, never assumed.
SEX = {"male": 1, "female": 2}

# How far below the member's level a slot may draw. Nobody comments in gear ten
# levels under them, and nothing above their level is legal.
BAND = 10
# `gear: tier` picks among the best few pieces the member can wear; `levelling`
# picks among the cheap end of the band. Both are documented producers rules
# over real rows, not a pool of invented items.
TOP_PICKS = 3
LOW_PICKS = 5


class LookError(RuntimeError):
    """The tables cannot answer, and no look may be invented."""


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def read_table(root: Path, name: str) -> tuple[list, list]:
    path = Path(root) / f"{name}.csv"
    if not path.is_file():
        raise LookError(
            f"no {path.name} in {root}. Export it before resolving looks:\n"
            f"  forge gamedata export --table {name} --wow <install> --defs <wowdbdefs> "
            f"--out {path}")
    with path.open(encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader.fieldnames or []), list(reader)


def slug(name: str) -> str:
    return "_".join(str(name).strip().lower().replace("-", " ").split())


class Tables:
    """The appearance tables of one client build, read once."""

    def __init__(self, root: Path):
        self.root = Path(root)
        if not self.root.is_dir():
            raise LookError(f"no client-table directory at {self.root}")
        self.build = self.root.name
        rows = {}
        for name in CUSTOMISATION_TABLES + ITEM_TABLES:
            _, rows[name] = read_table(self.root, name)
        self.rows = {name: len(table) for name, table in rows.items()}

        self.models = {_int(r["ID"]): r for r in rows["ChrModel"]}
        self.races = {_int(r["ID"]): r for r in rows["ChrRaces"]}
        self.reqs = {_int(r["ID"]): r for r in rows["ChrCustomizationReq"]}

        self.options_by_model = {}
        for row in rows["ChrCustomizationOption"]:
            self.options_by_model.setdefault(_int(row["ChrModelID"]), []).append(row)
        for options in self.options_by_model.values():
            options.sort(key=lambda r: (_int(r["OrderIndex"], 0), _int(r["ID"])))

        self.choices_by_option = {}
        for row in rows["ChrCustomizationChoice"]:
            self.choices_by_option.setdefault(
                _int(row["ChrCustomizationOptionID"]), []).append(row)
        for choices in self.choices_by_option.values():
            # UI order, then id: a stable order that never depends on file row
            # order. It exists so a rebuild reads the same pool twice, not so a
            # choice can be addressed as "the Nth".
            choices.sort(key=lambda r: (_int(r["UiOrderIndex"], 0), _int(r["ID"])))

        self.items = {_int(r["ID"]): r for r in rows["Item"]}
        self.sparse = {_int(r["ID"]): r for r in rows["ItemSparse"]}

    # ---------------------------------------------------------- customisation
    def model_id(self, race: str, gender: str) -> int:
        wanted = race.strip().lower().replace(" ", "")
        race_id = next((rid for rid, row in self.races.items()
                        if str(row.get("Name_lang", "")).strip().lower()
                        .replace(" ", "") == wanted), None)
        if race_id is None:
            raise LookError(f"no race called {race!r} in ChrRaces")
        sex = SEX.get(gender.strip().lower())
        if sex is None:
            raise LookError(f"{gender!r} is not a sex this client numbers")
        model = 2 * (race_id - 1) + sex
        row = self.models.get(model)
        if row is None:
            raise LookError(f"ChrRaces {race_id} + {gender} is ChrModel {model}, "
                            f"which this build does not ship")
        # The formula is only trusted because the model's own row agrees.
        if _int(row["Sex"]) != sex - 1:
            raise LookError(f"ChrModel {model} is sex {row['Sex']}, not {gender}")
        return model

    def verdict(self, choice: dict, klass: str) -> tuple[bool, str]:
        """May a member of `klass` take this choice? The reason either way."""
        req_id = _int(choice.get("ChrCustomizationReqID"), 0)
        if not req_id:
            return True, "free"
        req = self.reqs.get(req_id)
        if req is None:
            return False, f"req {req_id} missing from ChrCustomizationReq"
        req_type = _int(req.get("ReqType"), 0)
        # A simulated commenter holds no achievement, quest or transmog
        # appearance, so a choice that requires one is not theirs to take.
        for column in ("ReqAchievementID", "ReqQuestID", "ReqItemModifiedAppearanceID",
                       "ReqItemAppearanceID"):
            if _int(req.get(column), 0):
                return False, f"{column} {req[column]}"
        if req_type & REQ_CLASS_BIT:
            mask = _int(req.get("ClassMask"), 0)
            bit = CLASS_BITS.get(klass)
            if bit is None:
                return False, f"class {klass!r} has no ClassMask bit"
            if mask != -1 and not mask & bit:
                return False, f"ClassMask {mask} excludes {klass}"
        return True, "requirement met"

    def pool(self, option: dict, klass: str) -> list:
        """The choices of one option this member may take, in UI order.

        Choices carrying a requirement this producer cannot evaluate (no class
        bit, no achievement, no quest — `ReqType` values 2 and 4 in this build)
        are ranked after the ones it can, and only taken when a model offers
        nothing else. They are not refused: the table still says this model has
        them; they are just not the first thing a simulated player is given.
        """
        choices = [choice for choice in self.choices_by_option.get(_int(option["ID"]), [])
                   if self.verdict(choice, klass)[0]]
        return ([choice for choice in choices if self.req_type(choice) in EVALUABLE]
                or choices)

    def req_type(self, choice: dict) -> int:
        req_id = _int(choice.get("ChrCustomizationReqID"), 0)
        req = self.reqs.get(req_id) if req_id else None
        return _int(req.get("ReqType"), 0) if req else 0

    # ---------------------------------------------------------------- armour
    def armour_rows(self, klass: str, inventory: tuple, level: int,
                    lowest: int = 0) -> list:
        """Legal items of a slot, best wear first.

        What a class may wear is the item's own `AllowableClass` mask, not a
        table of ours: a warrior is allowed mail below 40 and plate after it, and
        this build's `Item` rows say so. The subclass is reported (`plate`,
        `mail`, ...) because it is the visible thing, but it is not an input —
        imposing "warriors wear plate" would leave every low-level warrior naked
        on a client that ships no plate below 40.

        Legal means the member may wear it: `RequiredLevel` at or below theirs
        and inside the band, the class mask (or -1) permits them, and the row is
        not a placeholder. Ordered by armour weight, then item level, then id, so
        the same level always yields the same list.
        """
        bit = CLASS_BITS.get(klass)
        if bit is None:
            raise LookError(f"{klass!r} is not one of Forever's nine classes")
        wanted = {str(value) for value in inventory}
        out = []
        for item_id, item in self.items.items():
            if item.get("ClassID") != "4":
                continue
            if item.get("InventoryType") not in wanted:
                continue
            sparse = self.sparse.get(item_id)
            if sparse is None:
                continue
            required = _int(sparse.get("RequiredLevel"), 0)
            if required <= 0 or required > level or required < lowest:
                continue
            allowed = _int(sparse.get("AllowableClass"), 0)
            if allowed not in (0, -1) and not allowed & bit:
                continue
            name = str(sparse.get("Display_lang", ""))
            if "[PH]" in name or name.startswith("PH]"):
                continue
            out.append((_int(item.get("SubclassID"), 0),
                        _int(sparse.get("ItemLevel"), 0), item_id,
                        _int(sparse.get("OverallQualityID"), 0)))
        out.sort(key=lambda row: (-row[0], -row[1], row[2]))
        return out


class ItemAppearance:
    """`ItemModifiedAppearance` -> `ItemAppearance` -> `ItemDisplayInfoID`.

    This is the join `wow-chat/view.py` and `client_items.AppearanceIndex`
    already use for item pages and icons. It is re-stated here as a two-dict
    read because the producer must not shell out and must not import a module
    that opens a database; the shape and the tie-break are the same: the item's
    lowest `OrderIndex`, then its lowest appearance id, so row order never
    decides which appearance an item wears.
    """

    def __init__(self, root: Path):
        _, appearances = read_table(root, "ItemAppearance")
        _, modified = read_table(root, "ItemModifiedAppearance")
        self.display_of = {}
        for row in appearances:
            appearance_id, display_id = _int(row["ID"]), _int(row.get("ItemDisplayInfoID"))
            if appearance_id and display_id:
                self.display_of[appearance_id] = display_id
        chosen = {}
        for row in modified:
            item_id = _int(row.get("ItemID"))
            appearance_id = _int(row.get("ItemAppearanceID"))
            if not item_id or not appearance_id:
                continue
            key = (_int(row.get("OrderIndex"), 1 << 30), appearance_id)
            if item_id not in chosen or key < chosen[item_id]:
                chosen[item_id] = key
        self.item = {}
        for item_id, (_, appearance_id) in chosen.items():
            display_id = self.display_of.get(appearance_id)
            if display_id:
                self.item[item_id] = (appearance_id, display_id)

    def of(self, item_id: int):
        return self.item.get(item_id)


def digest(seed: str, axis: str) -> int:
    """The member's seed, extended by one axis name. No clock, no random."""
    return int.from_bytes(hashlib.sha256(f"moonbrook:look:{seed}:{axis}".encode()).digest()[:8],
                          "big")


def proficiency(klass: str, level: int) -> int:
    """The heaviest armour subclass this class may wear at this level."""
    cap = PROFICIENCY[klass]
    if level < PROFICIENCY_LEVEL and cap > 1:
        cap -= 1
    return cap


def resolve_armour(tables: Tables, appearance: ItemAppearance, member: dict) -> tuple[dict, list]:
    """One item per slot, from the rows this build ships. Missing slots are named."""
    klass = member["class"].strip().lower()
    level = _int(member["level"], 0)
    if klass not in CLASS_BITS:
        raise LookError(f"{klass!r} is not one of Forever's nine classes")
    cap = proficiency(klass, level)
    plan = [ROBE] if klass in ROBE_CLASSES else [CHEST]
    plan += [slot for slot in SLOTS if slot[0] not in ("chest", "robe")]
    picked, missing = {}, []
    for slot, inventory in plan:
        # A levelling character wears what people wear while levelling; a capped
        # one wears the best piece they can. That is the only difference the band
        # makes — nothing above the member's own level is ever legal.
        lowest = level - BAND if member.get("gear") == "levelling" else 0
        rows = [row for row in tables.armour_rows(klass, inventory, level, lowest)
                if row[0] <= cap]
        # `gear: tier` means raid gear, which the item's own quality says; a
        # levelling character wears the ordinary end of the band. Both are
        # filters on the client's OverallQualityID, not a judgement about the
        # item's name.
        if member.get("gear") == "levelling":
            ranked = [row for row in rows if row[3] <= 3] or rows
            ranked = sorted(ranked, key=lambda row: (-row[0], row[1], row[2]))[:LOW_PICKS]
        else:
            ranked = [row for row in rows if row[3] >= 4] or rows
            ranked = ranked[:TOP_PICKS]
        if not ranked:
            missing.append(f"armour:{slot}")
            continue
        start = digest(member["seed"], f"armour:{slot}") % len(ranked)
        for offset in range(len(ranked)):
            subclass, ilvl, item_id, quality = ranked[(start + offset) % len(ranked)]
            found = appearance.of(item_id)
            if found is None:
                # The item ships in Item/ItemSparse but carries no appearance
                # row, so there is no art to name. Try the next one; if none of
                # the band has art, the slot stays empty and says so.
                continue
            appearance_id, display_id = found
            sparse = tables.sparse[item_id]
            picked[slot] = {
                "table": "ItemModifiedAppearance",
                "item": item_id,
                "appearance": appearance_id,
                "display": display_id,
                "subclass": SUBCLASS[subclass],
                "required_level": _int(sparse.get("RequiredLevel"), 0),
                "item_level": ilvl,
                "quality": quality,
                "name": str(sparse.get("Display_lang", "")).strip(),
            }
            break
        else:
            missing.append(f"armour:{slot}")
    return picked, missing


def resolve_member(tables: Tables, appearance: ItemAppearance, member: dict) -> dict:
    """One member's look, or `None` and a reason when the tables cannot answer."""
    klass = member["class"].strip().lower()
    model = tables.model_id(member["race"], member["gender"])
    axes, unresolved = {}, []
    for option in tables.options_by_model.get(model, []):
        pool = tables.pool(option, klass)
        name = slug(option.get("Name_lang", ""))
        if not name:
            continue
        if not pool:
            unresolved.append(f"axis:{name}")
            continue
        choice = pool[digest(member["seed"], f"axis:{name}") % len(pool)]
        req_id = _int(choice.get("ChrCustomizationReqID"), 0)
        req = tables.reqs.get(req_id) if req_id else None
        axes[name] = {
            "table": "ChrCustomizationChoice",
            "option": _int(option["ID"]),
            "choice": _int(choice["ID"]),
            "allowed": len(pool),
            "req": req_id,
            "req_type": _int(req.get("ReqType"), 0) if req else 0,
        }
    if not axes:
        raise LookError(f"ChrModel {model} has no customisation option a "
                        f"{member['class']} may take")
    armour, missing = resolve_armour(tables, appearance, member)
    look = {
        "race": member["race"],
        "gender": member["gender"],
        "class": member["class"],
        "level": _int(member["level"]),
        "model": model,
        "axes": axes,
        "armour": armour,
    }
    if missing or unresolved:
        look["unresolved"] = sorted(set(missing + unresolved))
    return look


def build(cast: dict, tables: Tables) -> dict:
    """The whole document: one entry per cast id, sorted, with its source block."""
    appearance = ItemAppearance(tables.root)
    looks, refused = {}, {}
    for member in cast["members"]:
        cast_id = member["id"]
        try:
            looks[cast_id] = resolve_member(tables, appearance, member)
        except LookError as exc:
            # No look and a named reason. A member with no face is a fact about
            # the tables; inventing one would be the bug.
            refused[cast_id] = str(exc)
    source = {
        "build": tables.build,
        "producer": "wow-sync/router/scripts/avatars/looks.py",
        "seed": 'sha256("moonbrook:look:" + cast.json member.seed + ":" + axis)',
        "tables": {name: {"build": tables.build, "rows": tables.rows[name]}
                   for name in CUSTOMISATION_TABLES + ITEM_TABLES},
    }
    document = {"source": source, "looks": looks}
    if refused:
        document["refused"] = refused
    return document


def load_cast(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LookError(f"cannot read {path}: {exc}")


def render(document: dict) -> str:
    """The bytes of `character_looks.json`: sorted keys, two spaces, one newline."""
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cast", type=Path,
                        default=ROOT / "wow-chat/data/comments/cast.json")
    parser.add_argument("--tables", type=Path, default=None,
                        help="client-table directory for one build "
                             "(default: the newest under client-tables/)")
    parser.add_argument("--out", type=Path,
                        default=ROOT / "wow-chat/data/comments/character_looks.json",
                        help="where the consumer's copy is written; it lives "
                             "beside cast.json so nothing has to cross modules")
    parser.add_argument("--check", action="store_true",
                        help="compare with --out instead of writing it")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    tables_dir = args.tables
    if tables_dir is None:
        if not TABLES_ROOT.is_dir():
            print(f"no client tables at {TABLES_ROOT}", file=sys.stderr)
            return 2
        builds = sorted((d for d in TABLES_ROOT.iterdir() if d.is_dir()),
                        key=lambda d: [int(p) for p in d.name.replace(".", "-").split("-")
                                       if p.isdigit()])
        if not builds:
            print(f"no build under {TABLES_ROOT}", file=sys.stderr)
            return 2
        tables_dir = builds[-1]

    try:
        cast = load_cast(args.cast)
        document = build(cast, Tables(tables_dir))
    except LookError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    text = render(document)

    refused = document.get("refused") or {}
    summary = {"ok": True, "build": document["source"]["build"],
               "looks": len(document["looks"]), "cast": len(cast["members"]),
               "refused": len(refused)}
    if args.check:
        try:
            on_disk = args.out.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"cannot read {args.out}: {exc}", file=sys.stderr)
            return 2
        if on_disk != text:
            print(f"{args.out} is not what the tables produce; re-run without --check",
                  file=sys.stderr)
            return 1
        if not args.quiet:
            print(json.dumps(summary))
        return 0
    args.out.write_text(text, encoding="utf-8")
    if not args.quiet:
        print(json.dumps(summary))
    return 0 if not refused else 1


if __name__ == "__main__":
    raise SystemExit(main())
