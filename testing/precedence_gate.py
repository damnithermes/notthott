#!/usr/bin/env python3
"""precedence_gate.py — every rendered field has a tier, and the tier order holds.

`docs/data-precedence.md` is the authority on which source answers which field.
This gate is why the table stays true after the card that wrote it:

  1. field coverage — every document key the item, quest, NPC, spell and set
     renderers read is mapped to a matrix field, and every mapped field is a
     matrix row. A new `item.get("...")` with no tier is red. The module-level
     field lists (`STAT_LABELS`, `SOURCE_SECTIONS`) are read as field surfaces
     too, because a key held in a tuple is read by `.get(key)` and a literal scan
     would miss it. A `(label, key)` table inside a renderer is read the same
     way: `_spell_facts` walks `(("Duration", "duration_ms"), ...)` and calls
     `spell.get(key)`, so the timer keys never appear beside a `.get`.
  2. tier order — a row whose answering tier ranks below a tier that can answer, in
     the row's own order, must carry a `reason:`; a row whose order deviates from
     the global ladder must carry one too. A silent downgrade is red.
  3. tier label — every surface in the matrix is a `view.py` schema id, every label
     the page table promises is still in `view.py`, and the answer functions the
     coverage scan depends on still exist. A renamed section or deleted function is
     red.

Static, no database, no network: CI runs `--self-test` first, then the live scan.
Exit 0 clean, 1 violations found.
"""
from __future__ import annotations

import ast
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = "docs/data-precedence.md"
VIEW = "wow-site/view.py"

TIERS = ("client", "snapshot", "server", "kb", "computed", "void")
# `snapshot` is tier 1's dated sub-rank: a client-cache export one build earlier.
# The document states the override per field; the gate ranks it between the
# installed build and the server so a field can declare the full order.
GLOBAL_ORDER = list(TIERS)
AVAILABLE = ("client", "server", "kb", "computed")

# The renderers whose document keys are answer fields. The auction and timeline
# screens carry their own aged documents and are out of this ladder's scope.
SCAN_SURFACES = ("item-page", "item-tooltip", "quest-page", "npc-page",
                 "spell-page", "set-page", "search-results")
ANSWER_FUNCTIONS = (
    "item_page", "item_tooltip", "_item_card", "_item_meta", "_stat_lines",
    "_damage", "_client_blocks", "_client_conflicts", "_icon_cell",
    "_quest_cell", "_quest_gains", "_quest_facts", "_quest_client_prose",
    "_quest_items", "quest_page", "npc_page", "_npc_facts",
    "_npc_classification", "_npc_item_rows", "_npc_quest_rows",
    "_source_rows", "spell_page", "_spell_facts", "_spell_effect_table",
    "_spell_grant_rows", "set_page", "_set_skill_line", "_set_piece_rows",
    "_set_bonus_rows", "_search_rows",
)
# A field list in a tuple is a field surface: `for key, label in STAT_LABELS:
# item.get(key)` never spells the key beside `.get`.
FIELD_TUPLES = ("STAT_LABELS", "SOURCE_SECTIONS")

# Document keys that are envelope, provenance or presentation, not answer fields.
# `pieces_status` is the readability flag on the set's stored JSON, and `counts`
# and `built_at` are the footer's provenance; none of them is a game fact.
# `tier` and `availability` are the provenance layer's block keys: a builder
# tags the block it just made and the card carries the chip its caller computed,
# and neither is a value read from the document.
PRESENTATION = {
    "item", "npc", "quest", "items", "npcs", "quests", "spells", "sets", "detail",
    "facts", "gains", "spell", "set", "pieces_status", "counts", "built_at",
    "client", "sources", "status", "build", "resolved", "source", "source_id",
    "stale", "name_matches", "columns", "rows", "title", "text", "kind_label",
    "tier", "availability",
}

# key -> matrix field(s) that key feeds. A shared key (`name`, `zone`) names every
# field it can draw; all of them must stay in the matrix.
FIELD_OF = {
    "id": ("entity.id",),
    "name": ("item.name", "quest.name", "npc.name", "spell.name", "set.name"),
    "quality": ("item.quality",),
    "quality_name": ("item.quality",),
    "item_class": ("item.class",),
    "subclass": ("item.class",),
    "slot": ("item.slot",),
    "item_level": ("item.item_level",),
    "required_level": ("item.required_level", "quest.required_level"),
    "bonding": ("item.bonding",),
    "is_unique": ("item.unique",),
    "speed": ("item.speed",),
    "dps": ("item.dps",),
    "dps_approx": ("item.dps",),
    "armor": ("item.armor",),
    "other_stats": ("item.stats",),
    "effects": ("item.effects", "spell.effects"),
    # Bare spell/item references in item prose (`Use: spell 370451`):
    # the producer joins the referenced KB row's recorded text into
    # these keys, and the view substitutes it (or the explicit
    # not-recorded phrase) into the effects text — the same item.effects
    # field, cleaned, not a second answer.
    "spell_ref_texts": ("item.effects",),
    "item_ref_texts": ("item.effects",),
    "sell_price_copper": ("item.sell_price",),
    "sell_price": ("item.sell_price",),
    # The item page's repair line: the read model's durability join state is
    # the one new document key, and the bill it feeds is `item.repair_cost`.
    "durability": ("item.repair_cost",),
    "buy_price_copper": ("item.buy_price",),
    "source_summary": ("item.source_summary",),
    "wowhead": ("item.wowhead",),
    "icon": ("item.icon",),
    "icon_file_data_id": ("item.icon",),
    "models": ("item.model",),
    # The drawn model is the same client fact as the appearance row: the display
    # id `models` resolves, drawn. A page that shows the picture and a page that
    # names the appearance share one tier, so one matrix row covers both.
    "render": ("item.model",),
    "min_damage": ("item.damage",),
    "max_damage": ("item.damage",),
    "chance": ("source.chance",),
    "extra": ("source.extra",),
    "min_level": ("source.level_band", "npc.level"),
    "max_level": ("source.level_band", "npc.level", "spell.level_band"),
    "zone": ("quest.zone", "npc.zone", "source.zone"),
    "place": ("quest.place",),
    "category": ("quest.category",),
    "quest_level": ("quest.level",),
    "faction": ("quest.faction", "npc.faction", "quest.reputation"),
    "repeatable": ("quest.repeatable",),
    "start_npc": ("quest.start_npc",),
    "end_npc": ("quest.end_npc",),
    "objectives": ("quest.objectives",),
    "objective_text": ("quest.objective_text",),
    "target_id": ("quest.objectives",),
    "target_name": ("quest.objectives",),
    "count": ("quest.objectives",),
    "text": ("quest.objectives",),
    "requirements": ("quest.required_items",),
    "rewards": ("quest.rewards",),
    "effect": ("quest.rewards",),
    "item_id": ("quest.rewards", "source.drop"),
    "gains": ("quest.xp",),
    "xp": ("quest.xp",),
    "reputation": ("quest.reputation",),
    "value": ("quest.reputation",),
    "chain": ("quest.chain",),
    "pre": ("quest.chain",),
    "next": ("quest.chain",),
    "description": ("quest.description", "spell.description"),
    "completion_text": ("quest.completion_text",),
    "flags": ("quest.flags",),
    "sharable": ("quest.flags",),
    "difficulty": ("quest.difficulty",),
    "band": ("quest.difficulty",),
    "at": ("quest.difficulty",),
    "provided_items": ("quest.provided_items",),
    "loot": ("source.drop",),
    "vendor": ("source.vendor",),
    # The vendor head's price check (t_131008be): how many of the list's KB
    # buy prices the pinned client dump confirms, and from which client
    # build. The counts are the `source.vendor` prices' own verification,
    # so they share that field's tier rather than growing a second row.
    "vendor_verification": ("source.vendor",),
    "checked": ("source.vendor",),
    "matched": ("source.vendor",),
    "client_build": ("source.vendor",),
    # The NPC page's map state (t_131008be): whether this host built a
    # spawn chart for the creature, from the pin cache the pinned dump's
    # spawn rows feed. `map` is the state document; the rest are its keys.
    "map": ("npc.spawn",),
    # The vendor repair answer (t_131008be round 3): the pinned dump's
    # creature_template.npcflag bitmask (UNIT_NPC_FLAG_REPAIR 0x1000),
    # recorded as dump evidence in the view; the KB creature rows carry
    # no npcflag column, so no KB key feeds it.
    "npcflag": ("npc.repair",),
    "available": ("npc.spawn",),
    "cache": ("npc.spawn",),
    "pins": ("npc.spawn",),
    "role": ("npc.quests",),
    "title": ("npc.title",),
    "friendly_to": ("npc.friendly_to",),
    "elite": ("npc.classification",),
    "kind": ("source.drop", "source.vendor", "source.quest", "source.object",
             "source.container", "source.crafted"),
    "drop": ("source.drop",),
    "object": ("source.object",),
    "container": ("source.container",),
    "crafted": ("source.crafted",),
    "quest": ("source.quest",),
    "subtext": ("spell.subtext",),
    "category_name": ("spell.category",),
    "category_id": ("spell.category",),
    "base_level": ("spell.level_band",),
    "duration_ms": ("spell.duration",),
    "cooldown_ms": ("spell.cooldown",),
    "dispel": ("spell.dispel",),
    "mechanic": ("spell.mechanic",),
    "grants": ("spell.grants",),
    "references": ("spell.references",),
    "set_name": ("set.name",),
    "pieces": ("set.pieces",),
    "profession": ("set.profession",),
    "required_skill": ("set.profession",),
    "required_skill_name": ("set.profession",),
    "required_skill_rank": ("set.profession",),
    "bonuses": ("set.bonuses",),
    # The duplicate set row's canonical twin (t_131008be): found by matching
    # the set name to the row whose pieces are named, so it shares the
    # pieces field's tier.
    "canonical_set": ("set.pieces",),
    "threshold": ("set.bonuses",),
    "spell_name": ("set.bonuses",),
    "spell_row": ("set.bonuses",),
    "effect_index": ("spell.effects",),
    "effect_type": ("spell.effects",),
    "base_points": ("spell.effects",),
    "radius": ("spell.effects",),
    "item_row": ("spell.effects",),
    "row": ("set.pieces",),
    "spell_id": ("entity.id",),
    "set_id": ("entity.id",),
}
# STAT_LABELS keys: every stat column the item card draws.
STAT_KEYS = ("agility", "strength", "stamina", "intellect", "spirit",
             "attack_power", "ranged_attack_power", "hit", "crit", "haste",
             "spell_power", "healing", "spell_damage", "mp5", "defense", "dodge",
             "parry", "block", "block_value", "bonus_armor", "fire_res",
             "frost_res", "nature_res", "shadow_res", "arcane_res")
for _stat in STAT_KEYS:
    FIELD_OF[_stat] = ("item.stats",)

CELL_COUNT = 9
SURFACE_LABEL = re.compile(r"`([^`]+)`")
BACKTICKED = re.compile(r"^`([^`]+)`$")


# --- document parsing ----------------------------------------------------------

def table_after(text, heading):
    """Data rows of the first markdown table below `heading`, as cell lists."""
    rows, inside = [], False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            inside = heading.lower() in stripped.lower()
            continue
        if not inside or not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(cell and set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append(cells)
    return rows


def parse_matrix(text):
    rows = table_after(text, "## The field matrix")
    matrix = {}
    problems = []
    if not rows:
        return matrix, ["matrix-missing: no table under '## The field matrix'"]
    header = rows[0]
    if len(header) != CELL_COUNT:
        problems.append(
            f"matrix-header: {len(header)} columns, expected {CELL_COUNT}"
            " (field, surfaces, client, server, kb, computed, answers today,"
            " order, note)")
    for row in rows[1:]:
        if len(row) != CELL_COUNT:
            problems.append(
                f"matrix-row: {len(row)} cell(s) in row {row[:1]}: {row}")
            continue
        match = BACKTICKED.match(row[0])
        if not match:
            problems.append(f"matrix-field: {row[0]!r} is not backticked")
            continue
        field = match.group(1)
        surfaces = [] if row[1].strip("—") == "" else [
            part.strip() for part in row[1].split(",") if part.strip()]
        avail = {}
        for tier, cell in zip(("client", "server", "kb", "computed"),
                              row[2:6]):
            word = cell.split()[0].rstrip(",;") if cell else ""
            if word not in ("yes", "partial", "no"):
                problems.append(
                    f"matrix-availability: {field} {tier}={cell!r} is not"
                    " yes/partial/no")
                word = "no"
            avail[tier] = word
        today_cell = row[6].strip()
        if today_cell.startswith("client+"):
            today = {part.strip() for part in today_cell.split("+")}
        else:
            today = {today_cell.split()[0]} if today_cell else set()
        order = [part.strip() for part in row[7].split(">") if part.strip()]
        matrix[field] = {
            "surfaces": surfaces,
            "avail": avail,
            "today": today,
            "today_cell": today_cell,
            "order": order,
            "note": row[8],
        }
    return matrix, problems


def parse_surfaces(text):
    rows = table_after(text, "## Pages that name their tier")
    surfaces, problems = {}, []
    if not rows:
        return surfaces, ["surface-table: no table under"
                          " '## Pages that name their tier'"]
    for row in rows[1:]:
        if len(row) < 2:
            problems.append(f"surface-row: {row} has fewer than 2 cells")
            continue
        match = BACKTICKED.match(row[0])
        if not match:
            problems.append(f"surface-row: {row[0]!r} is not backticked")
            continue
        surfaces[match.group(1)] = SURFACE_LABEL.findall(row[1])
    return surfaces, problems


# --- source scans --------------------------------------------------------------

def view_ast(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def tuple_loop_keys(node):
    """Keys a renderer reads through a local `(label, key)` table.

    `_spell_facts` spells its timers as
    `for label, key in (("Duration", "duration_ms"), ...): _ms(spell.get(key))`,
    so the document key is a loop variable and never sits beside a `.get`. Only
    a second target that the loop body passes to a `.get(...)` counts; a table
    of pre-read values (`for label, value in (("Level", level), ...)`) is not a
    field surface.
    """
    keys = set()
    for loop in ast.walk(node):
        if not isinstance(loop, ast.For) or not isinstance(loop.target, ast.Tuple):
            continue
        targets = loop.target.elts
        if len(targets) < 2 or not isinstance(targets[1], ast.Name):
            continue
        read = {call.args[0].id for call in ast.walk(loop)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "get" and call.args
                and isinstance(call.args[0], ast.Name)}
        if targets[1].id not in read:
            continue
        picked = [pair.elts[1].value for pair in getattr(loop.iter, "elts", ())
                  if isinstance(pair, ast.Tuple) and len(pair.elts) >= 2
                  and isinstance(pair.elts[1], ast.Constant)
                  and isinstance(pair.elts[1].value, str)]
        if picked:
            keys.update(picked)
    return keys


def renderer_keys(tree):
    """Keys read by the answer renderers, plus the field-list tuples."""
    found, missing = {}, []
    present = {node.name for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef)}
    for name in ANSWER_FUNCTIONS:
        if name not in present:
            missing.append(name)
            continue
        node = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name == name)
        loop_keys = tuple_loop_keys(node)
        for key in loop_keys:
            found.setdefault(key, set()).add(name)
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == "get"
                    and sub.args and isinstance(sub.args[0], ast.Constant)
                    and isinstance(sub.args[0].value, str)):
                found.setdefault(sub.args[0].value, set()).add(name)
            elif (isinstance(sub, ast.Subscript)
                  and isinstance(sub.slice, ast.Constant)
                  and isinstance(sub.slice.value, str)):
                found.setdefault(sub.slice.value, set()).add(name)
    for name in FIELD_TUPLES:
        node = next((n for n in ast.walk(tree)
                     if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == name
                             for t in n.targets)), None)
        if node is None:
            missing.append(name)
            continue
        # A field list groups (key, label[, columns]); only the first cell is the
        # document key. Reading the label too would demand a tier for "Agility".
        for elt in getattr(node.value, "elts", []):
            if (isinstance(elt, ast.Tuple) and elt.elts
                    and isinstance(elt.elts[0], ast.Constant)
                    and isinstance(elt.elts[0].value, str)):
                found.setdefault(elt.elts[0].value, set()).add(name)
    return found, missing


def schema_ids(tree):
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "SCHEMAS"
                        for t in node.targets)
                and isinstance(node.value, ast.Dict)):
            return {key.value for key in node.value.keys
                    if isinstance(key, ast.Constant) and isinstance(key.value, str)}
    return set()


# --- checks --------------------------------------------------------------------

def check_coverage(violations, tree, matrix):
    keys, missing = renderer_keys(tree)
    for name in missing:
        violations.append(
            f"{VIEW}: answer-function: {name!r} is gone; rule 1 cannot see what"
            " that renderer reads")
    mapped = {field for fields in FIELD_OF.values() for field in fields}
    for key in sorted(keys):
        if key in FIELD_OF:
            for field in FIELD_OF[key]:
                if field not in matrix:
                    violations.append(
                        f"{DOC}: field-coverage: {key!r} is mapped to {field!r},"
                        " which has no matrix row")
        elif key in PRESENTATION:
            continue
        else:
            readers = ", ".join(sorted(keys[key]))
            violations.append(
                f"{VIEW}: field-coverage: {readers} reads {key!r} with no tier;"
                " add it to the field matrix and FIELD_OF")
    for field, row in matrix.items():
        rendered = any(surface in SCAN_SURFACES for surface in row["surfaces"])
        if rendered and field not in mapped:
            violations.append(
                f"{DOC}: matrix-phantom: {field!r} is claimed as rendered but no"
                " renderer key maps to it")


def check_order(violations, matrix):
    for field, row in matrix.items():
        order = row["order"]
        if not order:
            violations.append(f"{DOC}: tier-order: {field!r} has no order")
            continue
        unknown = [tier for tier in order if tier not in TIERS]
        if unknown:
            violations.append(
                f"{DOC}: tier-order: {field!r} names unknown tier(s)"
                f" {unknown}")
        reason = "reason:" in row["note"].lower()
        subsequence = [tier for tier in GLOBAL_ORDER if tier in order]
        if order != subsequence and not reason:
            violations.append(
                f"{DOC}: tier-order: {field!r} order {'>'.join(order)} deviates"
                " from the global ladder with no reason:")
            continue
        answering = row["today"] & set(TIERS)
        if not answering:
            violations.append(
                f"{DOC}: tier-order: {field!r} answers today="
                f"{row['today_cell']!r}, which names no tier")
            continue
        ranked = [tier for tier in order if tier in answering]
        if not ranked:
            violations.append(
                f"{DOC}: tier-order: {field!r} answers today from a tier outside"
                " its own order")
            continue
        top = ranked[0]
        available = {tier for tier in AVAILABLE if row["avail"].get(tier) in
                     ("yes", "partial")}
        higher = [tier for tier in order[:order.index(top)] if tier in available]
        if higher and not reason:
            violations.append(
                f"{DOC}: tier-order: {field!r} answers from {top} while"
                f" {', '.join(higher)} can answer; record a reason:")


def check_labels(violations, tree, text, matrix, surfaces):
    schemas = schema_ids(tree)
    if not schemas:
        violations.append(f"{VIEW}: tier-label: no SCHEMAS dict found")
        return
    for surface in SCAN_SURFACES:
        if surface not in schemas:
            violations.append(
                f"{VIEW}: tier-label: scanned surface {surface!r} is not a"
                " SCHEMAS id any more")
        if surface not in surfaces:
            violations.append(
                f"{DOC}: tier-label: surface {surface!r} has no row in 'Pages"
                " that name their tier'")
    for field, row in matrix.items():
        for surface in row["surfaces"]:
            if surface not in schemas:
                violations.append(
                    f"{DOC}: tier-label: {field!r} names surface {surface!r},"
                    " which is not a view.py schema id")
    for surface, labels in surfaces.items():
        if surface not in schemas:
            violations.append(
                f"{DOC}: tier-label: surface {surface!r} is not a view.py"
                " schema id")
        if not labels:
            violations.append(
                f"{DOC}: tier-label: surface {surface!r} promises no label")
        for label in labels:
            if label not in text:
                violations.append(
                    f"{VIEW}: tier-label: surface {surface!r} promises"
                    f" {label!r}, which is no longer in the renderer")


def run_checks(root):
    violations = []
    doc_path, view_path = root / DOC, root / VIEW
    if not doc_path.is_file():
        return [f"{DOC}: missing-doc: the precedence document is gone"]
    if not view_path.is_file():
        return [f"{VIEW}: missing-view: the renderer is gone"]
    text = doc_path.read_text(encoding="utf-8")
    matrix, problems = parse_matrix(text)
    surfaces, surface_problems = parse_surfaces(text)
    violations.extend(problems)
    violations.extend(surface_problems)
    tree = view_ast(view_path)
    check_coverage(violations, tree, matrix)
    check_order(violations, matrix)
    check_labels(violations, tree, view_path.read_text(encoding="utf-8"),
                 matrix, surfaces)
    return violations


def report(violations):
    if violations:
        print(f"FAIL - {len(violations)} precedence violation(s)")
        for line in violations:
            print(f"  {line}")
        return 1
    print("PASS - every rendered field has a tier, the order holds, and each"
          " answer surface names its tier")
    return 0


# --- self-test -----------------------------------------------------------------

def self_test():
    failures = 0
    planted = 0
    with tempfile.TemporaryDirectory(prefix="precedence-gate-") as tmp:
        base = Path(tmp)
        clean = base / "clean"
        (clean / DOC).parent.mkdir(parents=True)
        (clean / VIEW).parent.mkdir(parents=True)
        (clean / DOC).write_bytes((ROOT / DOC).read_bytes())
        (clean / VIEW).write_bytes((ROOT / VIEW).read_bytes())

        clean_violations = run_checks(clean)
        if clean_violations:
            print("SELFTEST FAIL - clean tree not green:")
            for line in clean_violations:
                print(f"  {line}")
            failures += 1

        def case(name, rel, mutate, expected):
            nonlocal failures, planted
            planted += 1
            tree = base / ("case-" + name.replace(" ", "-"))
            (tree / DOC).parent.mkdir(parents=True)
            (tree / VIEW).parent.mkdir(parents=True)
            (tree / DOC).write_bytes((ROOT / DOC).read_bytes())
            (tree / VIEW).write_bytes((ROOT / VIEW).read_bytes())
            target = tree / rel
            target.write_text(mutate(target.read_text(encoding="utf-8")),
                              encoding="utf-8")
            found = [line for line in run_checks(tree) if expected in line]
            if not found:
                print(f"SELFTEST FAIL - {name}: expected {expected!r}, got")
                for line in run_checks(tree):
                    print(f"  {line}")
                failures += 1

        def drop_matrix_row(field):
            """The planted form of "this renderer's key lost its tier"."""
            def mutate(text):
                return "\n".join(
                    line for line in text.splitlines()
                    if not line.startswith(f"| `{field}` |")) + "\n"
            return mutate

        case("a new document key with no tier", VIEW,
             lambda t: t.replace(
                 "def item_page(document):",
                 "def item_page(document):\n    document.get(\"made_up_fact\")"),
             "field-coverage")
        case("a row answered below an available tier, no reason", DOC,
             lambda t: t.replace(
                 "| `item.required_level` | item-page, item-tooltip | yes |"
                 " partial | yes | no | kb | client>server>kb | 0 differ over"
                 " 19,377, and the client block does not print it. reason: the"
                 " client block draws name, quality, item level, prices and icon"
                 " only; adding required level is a display change with its own"
                 " card, not a source flip. |",
                 "| `item.required_level` | item-page, item-tooltip | yes |"
                 " partial | yes | no | kb | client>server>kb | 0 differ over"
                 " 19,377, and the client block does not print it. |"),
             "tier-order")
        case("a promised tier label removed from the renderer", VIEW,
             lambda t: t.replace("From the game client (", "Client rows"),
             "tier-label")

        # One case per §5 growth renderer: drop the row its key maps to and the
        # gate must name the key. A row that no renderer read would otherwise
        # be deletable without a word.
        for field in ("spell.grants", "spell.effects", "set.pieces",
                      "set.bonuses", "set.profession", "set.name",
                      # The quest page's place/category pair: `place` is the KB's
                      # own where and `category` is the QuestSort word, and a row
                      # either one loses must name the key its renderer reads.
                      "quest.place", "quest.category"):
            case(f"the tier for {field} is gone", DOC,
                 drop_matrix_row(field), f"'{field}', which has no matrix row")
        # `_spell_facts` reads its timers from a `(label, key)` table, so this
        # case is the one that proves the tuple scan, not just the `.get` scan.
        case("the tier for spell.duration is gone (a tuple-held key)", DOC,
             drop_matrix_row("spell.duration"),
             "'duration_ms' is mapped to 'spell.duration', which has no matrix row")

        # The scan has to reach the helpers, not only the page functions.
        case("a new spell fact with no tier", VIEW,
             lambda t: t.replace(
                 "def _spell_facts(spell):",
                 "def _spell_facts(spell):\n    spell.get(\"made_up_spell_fact\")"),
             "reads 'made_up_spell_fact' with no tier")
        case("a new set-bonus key with no tier", VIEW,
             lambda t: t.replace(
                 "def _set_bonus_rows(bonuses):",
                 "def _set_bonus_rows(bonuses):\n    bonuses[0].get(\"made_up_bonus_fact\")"),
             "reads 'made_up_bonus_fact' with no tier")

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print(f"PASS - clean tree green, every planted defect caught ({planted})")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    root = ROOT
    if "--root" in argv:
        root = Path(argv[argv.index("--root") + 1]).resolve()
    return report(run_checks(root))


if __name__ == "__main__":
    sys.exit(main())
