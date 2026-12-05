#!/usr/bin/env python3
"""make_cast.py — write `cast.json`, the Archive's roster, from fixed pools.

The roster is data: `comments.py` reads it and never invents a commenter at
request time. This script is the one place the roster is built, and it is
deterministic — re-running it rewrites the same hundred people in the same
order. The seed for each member is `sha256("moonbrook:cast:<index>")`, so a
cast member is the same person on every page, every rebuild and every host.

Owner rules encoded here:
  * race and class are drawn together, restricted to combinations the game
    actually allowed, so nobody is a gnome druid;
  * orc, troll and tauren names come from their own pools; everyone else draws
    from a shared pool;
  * levels are mixed on purpose — roughly a third still levelling, a quarter in
    the 45-54 stretch, the rest at or near the cap — so a comment can be a
    level 40 warrior's or a level 58 priest's;
  * gear follows level: below 55 it is levelling greens, above it mostly tier,
    with the occasional capped raider still in greens because that is funny.

This script does **not** decide what anyone looks like. `wow-sync` owns that:
its avatars look producer resolves each member's skin, face, hair and class
armour from the client's own tables and writes `character_looks.json` beside
this file. One producer, one seed, one file. This script reads that file and
embeds it as `look` on each member; a member the tables could not resolve
carries `"look": null` and the reason, and is never given a stand-in. The exact
commands are in wow-sync's `character-avatars` recipe.

Run:

    python3 wow-chat/data/comments/make_cast.py
    python3 wow-chat/data/comments/make_cast.py --check

`--check` rebuilds the roster in memory and compares it with the committed file
instead of writing: exit 0 when the bytes agree, 1 when they do not (naming the
first member that differs), 2 when the roster cannot be built. Same shape and
exit codes as the look producer's `looks.py --check`, because both files make
the same promise — a committed artefact is the bytes its script emits.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOOKS = HERE / "character_looks.json"
SIZE = 100


class CastError(Exception):
    """The roster cannot be built — a missing producer file, a spent name pool."""


CLASSES = ("Warrior", "Paladin", "Hunter", "Rogue", "Priest",
           "Shaman", "Mage", "Warlock", "Druid")
COLOURS = {
    "Warrior": "#C79C6E", "Paladin": "#F58CBA", "Hunter": "#ABD473",
    "Rogue": "#FFF569", "Priest": "#FFFFFF", "Shaman": "#0070DE",
    "Mage": "#69CCF0", "Warlock": "#9482C9", "Druid": "#FF7D0A",
}
# Race → classes the game allowed, and the faction the race belongs to.
RACES = {
    "Human": ("Alliance", ("Warrior", "Paladin", "Rogue", "Priest", "Mage", "Warlock")),
    "Dwarf": ("Alliance", ("Warrior", "Paladin", "Rogue", "Priest", "Hunter")),
    "Night Elf": ("Alliance", ("Warrior", "Druid", "Rogue", "Priest", "Hunter")),
    "Gnome": ("Alliance", ("Warrior", "Rogue", "Mage", "Warlock")),
    "Orc": ("Horde", ("Warrior", "Hunter", "Rogue", "Shaman", "Warlock")),
    "Undead": ("Horde", ("Warrior", "Rogue", "Priest", "Mage", "Warlock")),
    "Tauren": ("Horde", ("Warrior", "Hunter", "Shaman", "Druid")),
    "Troll": ("Horde", ("Warrior", "Hunter", "Rogue", "Priest", "Shaman", "Mage")),
}
# Orc, troll and tauren draw from their own names. Everyone else shares.
RACE_NAMES = {
    "Orc": {
        "male": ("Grimmar", "Thokk", "Ogg", "Grull", "Kazrak", "Durok", "Zugg",
                 "Hurl", "Nark", "Urthak", "Gromm", "Malkor", "Shagrat", "Ruk"),
        "female": ("Zugra", "Targa", "Mogra", "Urza", "Kagra", "Shelur",
                   "Gorsha", "Dralka", "Ugtha", "Brakka"),
    },
    "Troll": {
        "male": ("Tusk", "Zekkal", "Jindu", "Rastak", "Volni", "Zulmar",
                 "Hakkan", "Molg", "Vekk", "Zanji", "Rhastu", "Kovo"),
        "female": ("Tazra", "Rhaza", "Jinna", "Sekki", "Volra", "Zuli",
                   "Hakka", "Mazra", "Senna", "Kazji"),
    },
    "Tauren": {
        "male": ("Halvor", "Bront", "Karn", "Tahu", "Wuntu", "Koru", "Mani",
                 "Wapha", "Ahn", "Tohar", "Grenn", "Maku"),
        "female": ("Mahra", "Ahnka", "Etu", "Tahka", "Wapha", "Kaya",
                   "Sunu", "Nehtu", "Pahra", "Wuna"),
    },
}
# Five races share one pool (human, dwarf, night elf, gnome, undead), so it has
# to be comfortably wider than the ~31 draws each gender will make.
SHARED_MALE = (
    "Marlow", "Brannick", "Fen", "Korrin", "Durn", "Pim", "Torvald", "Harwin",
    "Dannel", "Rook", "Ivo", "Bram", "Osric", "Aldous", "Rowan", "Silas",
    "Milo", "Quincy", "Corin", "Jasper", "Magnus", "Odo", "Perrin", "Ulric",
    "Walter", "Bertram", "Doran", "Ewan", "Gideon", "Hollis", "Imre", "Jory",
    "Lachlan", "Niall", "Piers", "Sten", "Tobias", "Vance", "Yorick", "Ansel",
    "Cormac", "Alder", "Duncan", "Emeric", "Fabian", "Gareth", "Hugo", "Irwin",
)
SHARED_FEMALE = (
    "Alenya", "Sephra", "Nyx", "Rilla", "Cordelia", "Sable", "Elspeth", "Wren",
    "Cassia", "Lorna", "Nell", "Tamsin", "Verity", "Greta", "Edda", "Petra",
    "Ada", "Hester", "Leda", "Nora", "Rosa", "Sorrel", "Thea", "Vesta",
    "Yara", "Cicely", "Freya", "Maren", "Orla", "Rhea", "Una", "Willa",
    "Zelda", "Dara", "Blythe", "Isolde", "Juliet", "Keris", "Linnet", "Maeve",
    "Nissa", "Odalys", "Perpetua", "Quenna", "Rosamund", "Sela", "Tilda", "Wynn",
)
GUILDS = ("The Moonbrook Nine", "Late Shift", "Guild Not Found",
          "Friendly Reminder", "The Archive Irregulars", "Casual Absurdity",
          "Raid Group B", "Definitely Real", "", "Tuesday Is Raid Night",
          "The Plot Armour", "Casual Tryhards", "Bank Alt Storage",
          "We Have A Tabard", "AFK At Flightmaster", "Loot Council of One")
PLAYED_SINCE = ("the open beta", "launch day", "patch 1.2", "patch 1.3",
                "patch 1.4", "patch 1.5", "patch 1.6", "patch 1.7", "patch 1.8",
                "patch 1.9", "October 2004", "a free trial in 2006")


def _n(*parts):
    digest = hashlib.sha256(("moonbrook:cast:" + ":".join(str(p) for p in parts))
                            .encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _level(index):
    if index < 34:
        return 8 + _n(index, "level") % 37          # 8-44, still levelling
    if index < 60:
        return 45 + _n(index, "level") % 10         # 45-54, the long middle
    # The cap has to be common: most pages worth commenting on require 60.
    if _n(index, "level") % 2:
        return 60
    return 55 + _n(index, "levelspread") % 5        # 55-59, nearly there


def load_looks(path=LOOKS):
    """The producer's file, keyed by cast id. Missing is an error, not an empty set."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CastError(
            f"cannot read {path}: {exc}\n"
            "Resolve the cast's looks first with wow-sync's avatars look "
            "producer (see its character-avatars recipe), then re-run this "
            "script.")
    return document


def build(looks=None):
    looks = load_looks() if looks is None else looks
    resolved, refused = looks.get("looks") or {}, looks.get("refused") or {}
    races = list(RACES)
    members = []
    used = set()
    for index in range(SIZE):
        race = races[_n(index, "race") % len(races)]
        faction, classes = RACES[race]
        klass = classes[_n(index, "class") % len(classes)]
        gender = "male" if _n(index, "gender") % 2 == 0 else "female"
        pool = RACE_NAMES.get(race, {}).get(gender)
        if not pool:
            pool = SHARED_MALE if gender == "male" else SHARED_FEMALE
        name = next((candidate for candidate in pool if candidate not in used),
                    None)
        if name is None:
            # Pools are sized so this should not happen; fail loudly instead of
            # silently duplicating a name.
            raise CastError(f"name pool exhausted at index {index} ({race} {gender})")
        used.add(name)
        level = _level(index)
        gear = "levelling"
        if level >= 55 and _n(index, "gear") % 4:
            gear = "tier"
        members.append({
            "id": name.lower(),
            "name": name,
            "gender": gender,
            "race": race,
            "class": klass,
            "level": level,
            "faction": faction,
            "colour": COLOURS[klass],
            "guild": GUILDS[_n(index, "guild") % len(GUILDS)],
            "played_since": PLAYED_SINCE[_n(index, "since") % len(PLAYED_SINCE)],
            "gear": gear,
            "seed": hashlib.sha256(f"moonbrook:cast:{index}".encode("utf-8"))
                            .hexdigest()[:16],
            # Embedded as resolved, never rebuilt here: the producer is the only
            # thing that decides an appearance (see the module docstring).
            "look": resolved.get(name.lower()),
            "look_reason": None if name.lower() in resolved else refused.get(
                name.lower(), "no look was produced for this member"),
        })
    return {
        "realm": "Moonbrook",
        "note": ("A roster of a hundred simulated players. Built once by "
                 "make_cast.py from fixed pools; ids, seeds and identities are "
                 "stable across rebuilds. `colour` is the class colour used by "
                 "the cold-cache disc. `look` is embedded from the client-table "
                 "producer in wow-sync, and is null where the tables could not "
                 "resolve a member: a substituted appearance would be invented."),
        "members": members,
    }


def render(document):
    """The bytes of `cast.json`: two spaces, member order kept, one newline."""
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def _first_difference(expected, actual):
    """Name the first member that differs between the build and the file.

    `expected` is the text the build produces, `actual` what is on disk. A
    reader fixing a drifted file wants the person, not byte offsets, so the two
    documents are compared as data and the first differing member is reported
    with the fields that disagree.
    """
    try:
        mine = json.loads(expected)
    except ValueError:                                  # the build cannot produce this
        return "the rebuild is not JSON"
    try:
        theirs = json.loads(actual)
    except ValueError:
        return "the committed file is not JSON"
    mine_members = mine.get("members") or []
    their_members = theirs.get("members") or []
    for index, (left, right) in enumerate(zip(mine_members, their_members)):
        if left == right:
            continue
        left = left if isinstance(left, dict) else {}
        right = right if isinstance(right, dict) else {}
        fields = sorted(key for key in set(left) | set(right)
                        if left.get(key) != right.get(key))
        who = left.get("id") or right.get("id") or f"index {index}"
        return (f"member {index} ({who}) differs at "
                f"{', '.join(fields) or 'the record itself'}")
    if len(mine_members) != len(their_members):
        return (f"the roster on disk has {len(their_members)} members, "
                f"the build makes {len(mine_members)}")
    fields = sorted(key for key in set(mine) | set(theirs)
                    if mine.get(key) != theirs.get(key))
    return f"the document differs at {', '.join(fields) or 'the top level'}"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Write cast.json, the Archive's roster, from fixed pools.")
    parser.add_argument("--out", type=Path, default=HERE / "cast.json",
                        help="the roster file (default: beside this script)")
    parser.add_argument("--check", action="store_true",
                        help="compare with --out instead of writing it")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    try:
        text = render(build())
    except CastError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.check:
        try:
            on_disk = args.out.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"cannot read {args.out}: {exc}", file=sys.stderr)
            return 2
        if on_disk != text:
            print(f"{args.out} is not what make_cast.py produces: "
                  f"{_first_difference(text, on_disk)}; "
                  f"re-run without --check", file=sys.stderr)
            return 1
        if not args.quiet:
            print(json.dumps({"ok": True, "members": SIZE, "out": str(args.out)}))
        return 0
    args.out.write_text(text, encoding="utf-8")
    if not args.quiet:
        print(f"wrote {args.out} ({SIZE} members)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
