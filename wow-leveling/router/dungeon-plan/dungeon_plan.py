#!/usr/bin/env python3
"""dungeon_plan.py — character + dungeon-set rule in, a ranked dungeon plan out.

Stdlib only, no build step, no model, no network at request time: the client
DB2 tables are read from the local install through `forge gamedata export`, the
world from the pinned SQL dump, and everything that decides an answer lives in
params.json with a named source. Invocation:

    python3 wow-leveling/router/dungeon-plan/dungeon_plan.py
    python3 wow-leveling/router/dungeon-plan/dungeon_plan.py --params <file> --json

Exit codes: 0 plan printed, 2 usage, 3 refused (named code on stderr).

Legs, in order: XP (per run, per hour, needed to 60), then loot EV (expected
vendor value per slot), then weights (the pluggable weights() applied to item
stats). Ranking is xp_per_hour, then loot_ev_gold, then weighted_ev.

CLI output note (comment 632 on t_ba07a0d2): `loot.ev_enabled` defaults to
false. Every loot expectation then renders as the owner's gap text rather than
a number, and every dump-derived figure carries a provenance label derived from
`sources.world_dump` (dump_id, dump_date=2026-10-14, unverified against live
realm). The model still computes the numbers; they are opt-in via the flag.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(os.environ.get("NOTTHOTT_HOME") or Path(__file__).resolve().parents[3])
HERE = Path(__file__).resolve().parent
DEFAULT_PARAMS = HERE / "params.json"
SCHEMA = "notthott-dungeon-plan/1"

# Caps on the bounded Lua table-literal reader. A dump arrives from a stranger's
# client; nothing here uses eval/compile or an interpreter.
MAX_LUA_CHARS = 8_000_000
MAX_LUA_DEPTH = 32
MAX_LUA_NODES = 250_000


class Refusal(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail

    def doc(self):
        return {"schema": SCHEMA, "refused": self.code, "detail": self.detail}


# ------------------------------------------------------------------ params

class Params:
    """The one parameter layer. Every key carries a value and a source."""

    def __init__(self, doc):
        if not isinstance(doc, dict) or not isinstance(doc.get("params"), dict):
            raise Refusal("params_shape", "params.json needs a 'params' object")
        self.doc = doc
        self.params = doc["params"]

    def keys(self):
        return sorted(self.params)

    def get(self, key):
        if key not in self.params:
            raise Refusal("missing_param", f"no param named {key!r}")
        return self.params[key]["value"]

    def source(self, key):
        return self.params.get(key, {}).get("source")


def load_params(path):
    p = Path(path)
    if not p.is_file():
        raise Refusal("unreadable_source", f"params file not found: {p}")
    try:
        return Params(json.loads(p.read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError) as exc:
        raise Refusal("params_shape", f"params.json: {exc}") from exc


def resolve(value):
    """A params path: ~ expands, absolute stays, relative resolves at ROOT."""
    p = Path(str(value))
    if p.is_absolute():
        return p
    if str(value).startswith("~"):
        return p.expanduser()
    return ROOT / p


def source_path(params, key):
    p = resolve(params.get(key))
    if not p.is_file():
        raise Refusal("unreadable_source",
                      f"{key} ({params.source(key)}): no file at {p}")
    return p


def rel(path):
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(Path(path).resolve())


# ------------------------------------------------------- bounded Lua reader

class LuaTable:
    """A parsed Lua table literal: named keys and an array part."""

    def __init__(self, named=None, array=None):
        self.named = named or {}
        self.array = array or []

    def get(self, key, default=None):
        return self.named.get(key, default)

    def __contains__(self, key):
        return key in self.named


class LuaReader:
    def __init__(self, text):
        if len(text) > MAX_LUA_CHARS:
            raise ValueError(f"Lua input exceeds {MAX_LUA_CHARS} chars")
        self.s = text
        self.i = 0
        self.n = len(text)
        self.nodes = 0

    def err(self, msg):
        return ValueError(f"Lua table literal at {self.i}: {msg}")

    def ws(self):
        while self.i < self.n:
            c = self.s[self.i]
            if c.isspace():
                self.i += 1
                continue
            if self.s.startswith("--[[", self.i):
                end = self.s.find("]]", self.i + 4)
                self.i = self.n if end < 0 else end + 2
                continue
            if self.s.startswith("--", self.i):
                end = self.s.find("\n", self.i + 2)
                self.i = self.n if end < 0 else end + 1
                continue
            break

    def string(self):
        q = self.s[self.i]
        self.i += 1
        buf = []
        while self.i < self.n:
            c = self.s[self.i]
            if c == "\\":
                if self.i + 1 >= self.n:
                    raise self.err("dangling escape")
                nxt = self.s[self.i + 1]
                buf.append({"n": "\n", "t": "\t", "r": "\r"}.get(nxt, nxt))
                self.i += 2
                continue
            if c == q:
                self.i += 1
                return "".join(buf)
            buf.append(c)
            self.i += 1
        raise self.err("unterminated string")

    def value(self, depth):
        if depth > MAX_LUA_DEPTH:
            raise self.err("too deep")
        self.nodes += 1
        if self.nodes > MAX_LUA_NODES:
            raise self.err("too many nodes")
        self.ws()
        if self.i >= self.n:
            raise self.err("unexpected end")
        c = self.s[self.i]
        if c == "{":
            return self.table(depth + 1)
        if c in ('"', "'"):
            return self.string()
        m = re.match(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", self.s[self.i:])
        if m:
            self.i += len(m.group(0))
            t = m.group(0)
            return float(t) if any(ch in t for ch in ".eE") else int(t)
        m = re.match(r"[A-Za-z_][A-Za-z_0-9]*", self.s[self.i:])
        if m:
            self.i += len(m.group(0))
            word = m.group(0)
            if word == "true":
                return True
            if word == "false":
                return False
            if word == "nil":
                return None
            return word
        raise self.err(f"unexpected {c!r}")

    def key(self):
        self.ws()
        if self.s[self.i] == "[":
            self.i += 1
            self.ws()
            if self.i >= self.n or self.s[self.i] not in ('"', "'"):
                raise self.err("expected quoted bracket key")
            k = self.string()
            self.ws()
            if self.i >= self.n or self.s[self.i] != "]":
                raise self.err("expected ]")
            self.i += 1
            self.ws()
            if self.i >= self.n or self.s[self.i] != "=":
                raise self.err("expected = after bracket key")
            self.i += 1
            return k
        m = re.match(r"[A-Za-z_][A-Za-z_0-9]*", self.s[self.i:])
        if m:
            save = self.i
            self.i += len(m.group(0))
            self.ws()
            if self.i < self.n and self.s[self.i] == "=":
                self.i += 1
                return m.group(0)
            self.i = save
        return None

    def table(self, depth):
        if self.s[self.i] != "{":
            raise self.err("expected {")
        self.i += 1
        named, array = {}, []
        while True:
            self.ws()
            if self.i >= self.n:
                raise self.err("unterminated table")
            if self.s[self.i] == "}":
                self.i += 1
                return LuaTable(named, array)
            save = self.i
            k = self.key()
            if k is None:
                self.i = save
                array.append(self.value(depth))
            else:
                named[k] = self.value(depth)
            self.ws()
            if self.i < self.n and self.s[self.i] == ",":
                self.i += 1
                continue
            if self.i < self.n and self.s[self.i] == "}":
                self.i += 1
                return LuaTable(named, array)
            raise self.err("expected , or }")


def parse_lua(text):
    return LuaReader(text).value(0)


def lua_assignment(text, needle):
    """Return the balanced {...} value of `<needle> = { ... }`, or None."""
    at = text.find(needle + " = {")
    if at < 0:
        return None
    start = text.find("{", at)
    depth, i, n = 0, start, len(text)
    quote = None
    while i < n:
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in ('"', "'"):
            quote = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


# -------------------------------------------------------------- client DB2

def client_table(table, params):
    """Read one client DB2 table as CSV rows through forge gamedata export."""
    cmd = str(params.get("sources.client_command")).split()
    if not cmd:
        raise Refusal("client_table_unreadable", "sources.client_command is empty")
    exe = os.environ.get("FORGE") or shutil.which(cmd[0]) or cmd[0]
    argv = [exe] + cmd[1:] + [
        "--table", table,
        "--defs", str(resolve(params.get("sources.wowdbdefs"))),
        "--wow", str(resolve(params.get("sources.wow_client"))),
    ]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Refusal("client_table_unreadable",
                      f"{table}: forge gamedata export failed: {exc}") from exc
    if done.returncode != 0:
        raise Refusal("client_table_unreadable",
                      f"{table}: forge exited {done.returncode}: "
                      f"{done.stderr.strip()[:400]}")
    lines = [ln for ln in done.stdout.splitlines()
             if ln and not ln.startswith("wowf ") and not ln.startswith(table + ":")]
    if not lines:
        raise Refusal("client_table_unreadable", f"{table}: export carried no rows")
    reader = csv.DictReader(lines)
    try:
        rows = list(reader)
    except csv.Error as exc:
        raise Refusal("client_table_unreadable", f"{table}: {exc}") from exc
    return rows


# ------------------------------------------------------------- world dump

def sql_rows(path, tables):
    """Stream `INSERT INTO <table> VALUES (...),(...);` tuples, one line at a time.

    The dump is 616 MB; only the named tables are parsed, and no line is held
    longer than the reader needs it. Quoted strings may contain commas, parens
    and escaped quotes; NULL is None, everything else is a string.
    """
    prefix = "INSERT INTO `"
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.startswith(prefix):
                continue
            end = line.find("` VALUES ")
            if end < 0:
                continue
            name = line[len(prefix):end]
            if name not in tables:
                continue
            i, n = end + len("` VALUES "), len(line)
            while i < n:
                if line[i] != "(":
                    break
                i += 1
                vals, j = [], i
                while j < n:
                    c = line[j]
                    if c == ")":
                        j += 1
                        break
                    if c == ",":
                        j += 1
                        continue
                    if c == "'":
                        k, buf = j + 1, []
                        while k < n:
                            if line[k] == "\\":
                                buf.append(line[k + 1])
                                k += 2
                                continue
                            if line[k] == "'":
                                if k + 1 < n and line[k + 1] == "'":
                                    buf.append("'")
                                    k += 2
                                    continue
                                break
                            buf.append(line[k])
                            k += 1
                        vals.append("".join(buf))
                        j = k + 1
                        continue
                    k = j
                    while k < n and line[k] not in (",", ")"):
                        k += 1
                    tok = line[j:k].strip()
                    vals.append(None if tok == "NULL" else tok)
                    j = k
                yield name, vals
                i = j
                if i < n and line[i] == ",":
                    i += 1
                else:
                    break


def load_world(params):
    """One pass for the five tables the plan reads from the dump."""
    dump = source_path(params, "sources.world_dump")
    clt_name = str(params.get("loot.creature_table"))
    ref_name = str(params.get("loot.reference_table"))
    tables = {str(params.get("kill.spawn_table")),
              str(params.get("kill.level_table")),
              str(params.get("kill.template_table")), clt_name, ref_name}
    spawns = defaultdict(lambda: defaultdict(int))   # map -> entry -> count
    levels = {}                                     # entry -> (min, max)
    templates = {}                                  # entry -> (class, xp_mod)
    clt = defaultdict(list)                         # entry -> [row]
    refs = defaultdict(list)                        # entry -> [row]
    for table, v in sql_rows(dump, tables):
        if table == params.get("kill.spawn_table"):
            spawns[int(v[2])][int(v[1])] += 1
        elif table == params.get("kill.level_table"):
            levels[int(v[0])] = (int(v[1]), int(v[2]))
        elif table == params.get("kill.template_table"):
            templates[int(v[0])] = (int(v[15]), float(v[31]))
        elif table == clt_name:
            clt[int(v[0])].append(v)
        elif table == ref_name:
            refs[int(v[0])].append(v)
    return {"path": rel(dump), "spawns": spawns, "levels": levels,
            "templates": templates, "clt": clt, "refs": refs}


# --------------------------------------------------------------- character

def read_talents(params):
    path = source_path(params, "sources.talents_dump")
    text = path.read_text(encoding="utf-8", errors="replace")
    body = lua_assignment(text, "HermesAddonDB")
    if body is None:
        raise Refusal("talents_unreadable", f"{rel(path)}: no HermesAddonDB table")
    try:
        root = parse_lua(body)
    except ValueError as exc:
        raise Refusal("talents_unreadable", f"{rel(path)}: {exc}") from exc
    chars = root.get("characters") if isinstance(root, LuaTable) else None
    if not isinstance(chars, LuaTable):
        raise Refusal("talents_unreadable", f"{rel(path)}: no characters table")
    key = str(params.get("character.dump_key"))
    ch = chars.get(key)
    if not isinstance(ch, LuaTable):
        raise Refusal("talents_unreadable",
                      f"{rel(path)}: no character {key!r} in characters table")
    block = ch.get("talents")
    if not isinstance(block, LuaTable):
        raise Refusal("talents_unreadable",
                      f"{rel(path)}: {key} has no talents block")
    trees = []
    t = block.get("trees")
    if isinstance(t, LuaTable):
        for row in t.array:
            if isinstance(row, LuaTable):
                trees.append({"name": row.get("name"),
                              "points": int(row.get("points") or 0)})
    ranks = {}
    nodes = block.get("nodes")
    if isinstance(nodes, LuaTable):
        for row in nodes.array:
            if isinstance(row, LuaTable) and row.get("name") is not None:
                ranks[str(row.get("name"))] = int(row.get("rank") or 0)
    digest = hashlib.sha256(json.dumps(ranks, sort_keys=True).encode()).hexdigest()[:16]
    return {"path": rel(path), "key": key, "trees": trees, "ranks": ranks,
            "spent": sum(t["points"] for t in trees), "digest": digest,
            "source": "addon dump talents block: trees[].points and nodes[].rank"}


def read_gear(params):
    path = source_path(params, "sources.armory")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Refusal("armory_unreadable", f"{rel(path)}: {exc}") from exc
    gear = {}
    for slot, item in (doc.get("gear") or {}).items():
        if isinstance(item, dict) and item.get("id") is not None:
            gear[slot] = {"id": int(item["id"]), "name": item.get("name"),
                          "stats": item.get("stats") or {}}
    identity = doc.get("identity") or {}
    return {"path": rel(path), "gear": gear,
            "identity": {k: identity.get(k) for k in ("class", "race", "level", "name")}}


# ----------------------------------------------------------------- weights

def weights(char_class, spec, level, talents, params):
    """weights(class, spec, level, talents): the pluggable value model.

    The signature takes talents even though the shipped SpecData.lua table
    ignores them, so a computed model can replace the table without changing
    any caller. `weights.implementation` selects one; `weights.talent_deltas`
    is the hook that lets a talent rank move a weight.
    """
    path = source_path(params, "sources.spec_data")
    text = path.read_text(encoding="utf-8")
    body = lua_assignment(text, "Gear.WEIGHT_BANDS")
    if body is None:
        raise Refusal("weights_unreadable",
                      f"{rel(path)}: no Gear.WEIGHT_BANDS assignment")
    try:
        bands = parse_lua(body)
    except ValueError as exc:
        raise Refusal("weights_unreadable", f"{rel(path)}: {exc}") from exc
    cls = bands.get(str(char_class).upper())
    if not isinstance(cls, LuaTable):
        raise Refusal("unknown_weights_row",
                      f"no WEIGHT_BANDS row for class {char_class!r}")
    sp = cls.get(str(spec).lower())
    if not isinstance(sp, LuaTable) or not sp.array:
        raise Refusal("unknown_weights_row",
                      f"no WEIGHT_BANDS row for {char_class}/{spec}")
    row = None
    for band in sp.array:
        if isinstance(band, LuaTable) and level <= int(band.get("upTo") or 0):
            row = band
            break
    if row is None:
        raise Refusal("unknown_weights_row",
                      f"no level band for {char_class}/{spec} at level {level}")
    w = row.get("weights")
    out = {k: float(v) for k, v in w.named.items()} if isinstance(w, LuaTable) else {}
    impl = str(params.get("weights.implementation"))
    if impl == "spec_data_talent_deltas":
        deltas = params.get("weights.talent_deltas")
        if isinstance(deltas, dict):
            for name, rank in talents["ranks"].items():
                for key, delta in (deltas.get(name) or {}).items():
                    out[str(key)] = out.get(str(key), 0.0) + float(delta) * rank
    elif impl != "spec_data":
        raise Refusal("unknown_weights_implementation", impl)
    return {"weights": out, "implementation": impl,
            "band_up_to": int(row.get("upTo")), "band_source": row.get("source"),
            "band_label": row.get("label"), "class": str(char_class).upper(),
            "spec": str(spec).lower(), "level": level,
            "source_path": rel(path),
            "talents_spent": talents["spent"], "talents_digest": talents["digest"]}


def stat_score(stats, stat_map, w):
    """A weighted score for a {stat: amount} map under alias lists."""
    total = 0.0
    for name, amount in stats.items():
        aliases = stat_map.get(name)
        if not aliases or amount is None:
            continue
        for alias in aliases:
            if alias in w:
                total += float(amount) * w[alias]
                break
    return total


# ---------------------------------------------------------------- item db

def item_rows(params, stat_map):
    path = source_path(params, "sources.item_db")
    cols = sorted(stat_map)
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        sql = "select id, slot, sell_price_copper, " + ", ".join(cols) + " from items"
        rows = {}
        for r in conn.execute(sql):
            rows[int(r["id"])] = {
                "slot": r["slot"], "sell": r["sell_price_copper"] or 0,
                "stats": {c: r[c] or 0 for c in cols},
            }
        conn.close()
    except sqlite3.Error as exc:
        raise Refusal("item_db_unreadable", f"{rel(path)}: {exc}") from exc
    return {"path": rel(path), "rows": rows}


# ------------------------------------------------------------------- loot

def count_mean(row, rule):
    lo, hi = int(row[7]), int(row[8])
    if rule == "mean":
        return (lo + hi) / 2
    raise Refusal("unsupported_count_rule", str(rule))


def template_ev(rows, refs, params, depth, seen):
    """Expected item occurrences for one loot template's rows.

    GroupId 0 rows roll independently at Chance percent. A GroupId > 0 group
    rolls once (probability min(sum(Chance), cap)/cap, or 1 when all Chance are
    0) and picks one row with probability Chance/sum (or equally). ItemType 1
    is a reference_loot_template chain, multiplied by the row's expected count.
    """
    out = defaultdict(float)
    groups = defaultdict(list)
    include_quest = bool(params.get("loot.include_quest_required"))
    loot_mode = int(params.get("loot.loot_mode"))
    cap = float(params.get("loot.group_chance_cap"))
    rule = str(params.get("loot.count_rule"))
    for r in rows:
        if int(r[4]) == 1 and not include_quest:
            continue
        if not (int(r[5]) & loot_mode):
            continue
        groups[int(r[6])].append(r)

    def add(row, p):
        count = count_mean(row, rule)
        if int(row[1]) == 0:
            out[int(row[2])] += p * count
            return
        ref = int(row[2])
        if depth <= 0 or ref in seen:
            return
        nested = template_ev(refs.get(ref, []), refs, params, depth - 1, seen | {ref})
        for item, ev in nested.items():
            out[item] += p * count * ev

    for gid, gl in groups.items():
        if gid == 0:
            for r in gl:
                add(r, min(float(r[3]), cap) / cap)
        else:
            total = sum(float(r[3]) for r in gl)
            roll = min(total, cap) / cap if total > 0 else 1.0
            for r in gl:
                share = float(r[3]) / total if total > 0 else 1 / len(gl)
                add(r, roll * share)
    return out


def pfquest_by_entry(params):
    """pfQuest percentages from the polestar item KB, indexed by npc id.

    Read only when loot.use_fallback is true: the card makes this a fallback,
    never the default. Values are drop percentages, not probabilities.
    """
    path = source_path(params, "sources.item_kb_fallback")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Refusal("fallback_unreadable", f"{rel(path)}: {exc}") from exc
    parts = str(params.get("loot.fallback_path")).split(".")
    out = defaultdict(list)
    for _item_id, item in doc.items():
        node = item
        for part in parts:
            node = (node or {}).get(part) if isinstance(node, dict) else None
        if not isinstance(node, dict):
            continue
        for npc, pct in node.items():
            try:
                out[int(npc)].append((int(_item_id), float(pct) / 100))
            except (TypeError, ValueError):
                continue
    return {"path": rel(path), "by_entry": out}


def loot_leg(dungeon, world, params, items, w):
    """Loot EV and weighted EV, aggregated per slot for one dungeon."""
    fallback = world.get("_fallback") if params.get("loot.use_fallback") else None
    ev = defaultdict(float)
    for entry, spawns in world["spawns"][dungeon["map"]].items():
        rows = world["clt"].get(entry)
        if rows:
            one = template_ev(rows, world["refs"], params,
                              int(params.get("loot.reference_depth")), {entry})
        elif fallback:
            one = {item: p for item, p in fallback["by_entry"].get(entry, [])}
        else:
            continue
        for item, expect in one.items():
            ev[item] += expect * spawns * dungeon["clear_fraction"]
    stat_map = params.get("weights.stat_map")
    copper = float(params.get("loot.copper_per_gold"))
    by_slot = {}
    for item, expect in ev.items():
        row = items["rows"].get(item)
        if row is None:
            continue
        slot = row["slot"] or "Non-equippable"
        score = stat_score(row["stats"], stat_map, w["weights"])
        bucket = by_slot.setdefault(slot, {"loot_ev_gold": 0.0,
                                           "weighted_ev": 0.0, "upgrade_ev": 0.0,
                                           "items": 0})
        bucket["loot_ev_gold"] += expect * row["sell"] / copper
        bucket["weighted_ev"] += expect * score
        bucket["items"] += 1
    equipped = {}
    if params.get("loot.upgrade_vs_equipped"):
        armory_map = params.get("weights.armory_stat_map")
        slot_map = params.get("weights.slot_map")
        for slot, gear in world.get("_gear", {}).items():
            mapped = slot_map.get(slot, slot)
            equipped[mapped] = max(equipped.get(mapped, 0.0),
                                   stat_score(gear["stats"], armory_map, w["weights"]))
    for slot, bucket in by_slot.items():
        row_score = bucket["weighted_ev"]
        bucket["upgrade_ev"] = max(0.0, row_score - equipped.get(slot, 0.0))
        for key in ("loot_ev_gold", "weighted_ev", "upgrade_ev"):
            bucket[key] = round(bucket[key], 4)
    return {"by_slot": dict(sorted(by_slot.items())),
            "loot_ev_gold": round(sum(b["loot_ev_gold"] for b in by_slot.values()), 4),
            "weighted_ev": round(sum(b["weighted_ev"] for b in by_slot.values()), 4)}


# --------------------------------------------------------------------- xp

def js_round(x):
    return math.floor(x + 0.5)


def zero_diff(level, table):
    for cap in sorted(int(k) for k in table if k != "inf"):
        if level <= cap:
            return float(table[str(cap)])
    return float(table["inf"])


def grey_level(level):
    if level <= 5:
        return 0
    if level <= 39:
        return level - level // 10 - 5
    if level <= 59:
        return level - level // 5 - 1
    return level - 9


def mob_xp(player, mob, elite, params):
    base = player * 5 + 45
    if mob >= player:
        v = base * (1 + 0.05 * min(mob - player, 4))
    elif mob <= grey_level(player):
        v = 0.0
    else:
        b = (mob * 5 + 45) if params.get("xp.forever_base") else base
        v = max(0.0, b * (1 - (player - mob) / zero_diff(player, params.get("xp.zero_diff_table"))))
    rule = str(params.get("xp.round"))
    if rule == "js_round":
        rounded = js_round(v)
    elif rule == "bankers":
        rounded = round(v)
    else:
        raise Refusal("unsupported_round_rule", rule)
    return rounded * (float(params.get("xp.elite_multiplier")) if elite else 1.0)


def level_curve(params):
    rows = client_table(str(params.get("xp.level_curve_table")), params)
    curve = {}
    for r in rows:
        try:
            curve[int(r["Level"])] = float(r["Experience"])
        except (KeyError, TypeError, ValueError):
            continue
    if not curve:
        raise Refusal("level_curve_unreadable", "LevelExperience export has no rows")
    return curve


def xp_leg(dungeon, world, params, level):
    total = 0.0
    level_rule = str(params.get("xp.mob_level_rule"))
    elite_rule = str(params.get("xp.elite_rule"))
    for entry, count in world["spawns"][dungeon["map"]].items():
        lv = world["levels"].get(entry)
        tpl = world["templates"].get(entry)
        if lv is None or tpl is None:
            continue
        lo, hi = lv
        if level_rule == "min":
            mob_level = lo
        elif level_rule == "max":
            mob_level = hi
        elif level_rule == "mean":
            mob_level = (lo + hi) / 2
        else:
            raise Refusal("unsupported_level_rule", level_rule)
        cls, xp_mod = tpl
        if elite_rule == "classification":
            elite = cls >= int(params.get("xp.elite_classification_min"))
        elif elite_rule == "all":
            elite = True
        elif elite_rule == "none":
            elite = False
        else:
            raise Refusal("unsupported_elite_rule", elite_rule)
        total += count * mob_xp(level, mob_level, elite, params) * xp_mod
    return total * float(params.get("xp.group_rate")) * dungeon["clear_fraction"]


# ------------------------------------------------------------------ travel

def hub_point(params):
    path = source_path(params, "sources.travel_inns")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Refusal("travel_unreadable", f"{rel(path)}: {exc}") from exc
    want = str(params.get("travel.hub"))
    for inn in doc.get("inns") or []:
        if inn.get("location") == want:
            return inn
    raise Refusal("unknown_hub", f"no inn named {want!r} in {rel(path)}")


def ui_bounds(params):
    path = source_path(params, "sources.ui_map_assignment")
    bounds = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                m = int(r["UiMapID"])
                bounds[m] = (float(r["Region_0"]), float(r["Region_1"]),
                             float(r["Region_3"]), float(r["Region_4"]))
            except (KeyError, ValueError):
                continue
    return bounds


def entrance_world(dungeon, params, bounds):
    ent = dungeon["entrance"]
    b = bounds.get(ent["map"])
    if b is None:
        raise Refusal("no_ui_map_bounds",
                      f"UiMapAssignment has no region for uiMapID {ent['map']}")
    mnx, mny, mxx, mxy = b
    wx = mnx + ent["x"] / 100 * (mxx - mnx)
    wy = (mxy - ent["y"] / 100 * (mxy - mny)) if params.get("travel.y_axis_inverted") \
        else (mny + ent["y"] / 100 * (mxy - mny))
    return wx, wy


def travel_minutes(dungeon, params, hub, bounds):
    wx, wy = entrance_world(dungeon, params, bounds)
    yards = math.hypot(wx - hub["wx"], wy - hub["wy"])
    yards *= float(params.get("travel.detour_factor"))
    speed = float(params.get("travel.run_speed_yards_per_second")) * 60
    if dungeon["_level"] >= int(params.get("travel.mount_level")):
        speed *= float(params.get("travel.mount_multiplier"))
    return yards / speed


def run_minutes(dungeon, params):
    lo = float(params.get("run.minutes_low"))
    hi = float(params.get("run.minutes_high"))
    a = float(params.get("run.low_level_anchor"))
    b = float(params.get("run.high_level_anchor"))
    mid = (dungeon["min_level"] + dungeon["max_level"]) / 2
    interp = lo + (hi - lo) * max(0.0, min(1.0, (mid - a) / (b - a)))
    floor = 60 / float(params.get("run.instances_per_hour_cap"))
    return max(interp, floor)


# --------------------------------------------------------------- plan build

def dungeon_set(params, world):
    rows = client_table("GroupFinderActivity", params)
    floor = int(params.get("dungeon_set.floor"))
    top = int(params.get("dungeon_set.top"))
    players = int(params.get("dungeon_set.max_players"))
    ent_path = source_path(params, "sources.entrances")
    try:
        entrances = json.loads(ent_path.read_text(encoding="utf-8"))["entrances"]
    except (ValueError, KeyError) as exc:
        raise Refusal("entrances_unreadable", f"{rel(ent_path)}: {exc}") from exc
    ent_by_instance = {}
    for e in entrances:
        ent_by_instance.setdefault(int(e["instance"]), e)
    by_map = {}
    for r in rows:
        try:
            mn, mx, mp = int(r["MinLevel"]), int(r["MaxLevelSuggestion"]), int(r["MaxPlayers"])
            mapid = int(r["MapID"])
        except (KeyError, TypeError, ValueError):
            continue
        if mn < floor or mx > top or mp != players:
            continue
        cur = by_map.get(mapid)
        if cur is None:
            by_map[mapid] = {"name": r["FullName_lang"], "min_level": mn, "max_level": mx}
        else:
            cur["min_level"] = min(cur["min_level"], mn)
            cur["max_level"] = max(cur["max_level"], mx)
    out = []
    for mapid in sorted(by_map):
        ent = ent_by_instance.get(mapid)
        if params.get("dungeon_set.require_entrance") and ent is None:
            continue
        if params.get("dungeon_set.require_spawns") and not world["spawns"].get(mapid):
            continue
        clear = params.get("dungeon_set.clear_fractions").get(str(mapid))
        if clear is None:
            clear = params.get("dungeon_set.clear_fraction_default")
        d = {"map": mapid, "name": by_map[mapid]["name"],
             "min_level": by_map[mapid]["min_level"],
             "max_level": by_map[mapid]["max_level"],
             "clear_fraction": float(clear),
             "entrance": None if ent is None else
                 {"key": ent["key"], "map": int(ent["map"]),
                  "x": float(ent["x"]), "y": float(ent["y"]), "source": ent.get("source")}}
        out.append(d)
    if not out:
        raise Refusal("no_dungeons",
                      f"GroupFinderActivity filter floor={floor} top={top} "
                      f"max_players={players} left no priced instance map")
    return out


def build_plan(params):
    char_class = str(params.get("character.class"))
    race = str(params.get("character.race"))
    level = int(params.get("character.level"))
    spec = str(params.get("character.spec"))
    talents = read_talents(params)
    gear = read_gear(params)
    world = load_world(params)
    world["_gear"] = gear["gear"]
    if params.get("loot.use_fallback"):
        world["_fallback"] = pfquest_by_entry(params)
    curve = level_curve(params)
    max_level = int(params.get("xp.max_level"))
    xp_to_next = curve.get(level)
    needed = sum(curve.get(l, 0) for l in range(level, max_level))
    w = weights(char_class, spec, level, talents, params)
    items = item_rows(params, params.get("weights.stat_map"))
    bounds = ui_bounds(params)
    hub = hub_point(params)
    dungeons = dungeon_set(params, world)
    cap = float(params.get("run.instances_per_hour_cap"))
    form_up = float(params.get("travel.form_up_minutes"))

    legs = []
    for d in dungeons:
        d["_level"] = level
        xp_run = xp_leg(d, world, params, level)
        travel = travel_minutes(d, params, hub, bounds) if d["entrance"] else 0.0
        run = run_minutes(d, params)
        per_hour = xp_run * min(cap, 60 / (travel + form_up + run))
        loot = loot_leg(d, world, params, items, w)
        legs.append({
            "map": d["map"], "name": d["name"],
            "min_level": d["min_level"], "max_level": d["max_level"],
            "clear_fraction": d["clear_fraction"],
            "spawn_rows": sum(world["spawns"][d["map"]].values()),
            "entrance": d["entrance"],
            "travel_minutes": round(travel, 3),
            "run_minutes": round(run, 3),
            "form_up_minutes": form_up,
            "xp_per_run": round(xp_run, 1),
            "xp_per_hour": round(per_hour, 1),
            "loot_ev_gold": loot["loot_ev_gold"],
            "loot_ev_per_slot": {s: b["loot_ev_gold"] for s, b in loot["by_slot"].items()},
            "weighted_ev": loot["weighted_ev"],
            "weighted_ev_per_slot": {s: b["weighted_ev"] for s, b in loot["by_slot"].items()},
            "upgrade_ev_per_slot": {s: b["upgrade_ev"] for s, b in loot["by_slot"].items()},
        })
    # XP leg first, then loot EV, then weights.
    legs.sort(key=lambda x: (-x["xp_per_hour"], -x["loot_ev_gold"],
                             -x["weighted_ev"], x["map"]))
    for rank, leg in enumerate(legs, 1):
        leg["rank"] = rank
    return {
        "schema": SCHEMA,
        "provenance": dump_provenance(params),
        "output": {"ev_enabled": bool(params.get("loot.ev_enabled")),
                   "gap_text": GAP_TEXT},
        "character": {
            "class": char_class, "race": race, "level": level, "spec": spec,
            "talents": talents, "gear_item_ids": {s: g["id"] for s, g in gear["gear"].items()},
            "armory_identity": gear["identity"],
        },
        "dungeon_set": {"floor": int(params.get("dungeon_set.floor")),
                        "top": int(params.get("dungeon_set.top")),
                        "max_players": int(params.get("dungeon_set.max_players"))},
        "xp": {"xp_to_next": xp_to_next, "needed_to_max": needed,
               "max_level": max_level, "group_rate": params.get("xp.group_rate"),
               "elite_multiplier": params.get("xp.elite_multiplier"),
               "mob_level_rule": params.get("xp.mob_level_rule"),
               "elite_rule": params.get("xp.elite_rule"),
               "level_curve_source": str(params.get("xp.level_curve_table"))},
        "weights": w,
        "travel": {"hub": params.get("travel.hub"),
                   "hub_wx": hub["wx"], "hub_wy": hub["wy"],
                   "form_up_minutes": form_up,
                   "instances_per_hour_cap": cap,
                   "run_minutes_floor": 60 / cap},
        "sources": {k: {"value": params.get(k), "source": params.source(k),
                        "path": rel(resolve(params.get(k))) if k.startswith("sources.") and
                        k != "sources.client_command" else None}
                    for k in params.keys() if k.startswith("sources.")},
        "dungeons": legs,
        "totals": {
            "spawn_rows": sum(l["spawn_rows"] for l in legs),
            "xp_per_full_clear_of_set": round(sum(l["xp_per_run"] for l in legs), 1),
            "loot_ev_gold": round(sum(l["loot_ev_gold"] for l in legs), 4),
            "weighted_ev": round(sum(l["weighted_ev"] for l in legs), 4),
        },
    }


# ------------------------------------------------------------ CLI output
# Owner's gap text (comments 630/632 on t_ba07a0d2): a loot expectation with no
# live-realm denominator renders as this reason, never as a computed number.
GAP_TEXT = "no live-realm sample; rates are VMaNGOS-derived and unverified"
PROV_LABEL = "unverified against live realm"

# Output fields whose value is a figure derived from the pinned world dump.
DUMP_EV_KEYS = ("loot_ev_gold", "loot_ev_per_slot", "weighted_ev",
                "weighted_ev_per_slot", "upgrade_ev_per_slot")


def dump_provenance(params):
    """dump_id/dump_date derived from the sources.world_dump param, not invented.

    The card's inventory comment (620) asks for provenance as parameters rather
    than assumptions; both come from the pinned dump's own filename, so they
    move when the dump param moves.
    """
    name = Path(str(params.get("sources.world_dump"))).stem
    m = re.search(r"(\d{4})_(\d{2})_(\d{2})", name)
    if not m:
        raise Refusal("no_dump_date",
                      f"{name}: no YYYY_MM_DD date in the world dump name")
    return {"dump_id": name, "dump_date": "-".join(m.groups()),
            "label": PROV_LABEL,
            "applies_to": "spawn rows, xp/run, xp/hour, totals and loot "
                          "expectations derived from sources.world_dump"}


def prov_tag(prov):
    """The three tokens every dump-derived figure must print."""
    return (f"[dump_id={prov['dump_id']} dump_date={prov['dump_date']} "
            f"{prov['label']}]")


def public_plan(plan):
    """CLI output document: when ev is disabled, EV numbers render as the gap.

    The model document is left intact (numbers stand); loot expectations that
    rest on a dump Chance with no live-realm denominator become the owner's gap
    text. Opt-in via loot.ev_enabled=true restores the numeric columns.
    """
    out = copy.deepcopy(plan)
    if out["output"]["ev_enabled"]:
        return out
    gap = out["output"]["gap_text"]
    for leg in out["dungeons"]:
        for key in DUMP_EV_KEYS:
            leg[key] = gap
    for key in ("loot_ev_gold", "weighted_ev"):
        out["totals"][key] = gap
    return out


def text_plan(plan):
    c = plan["character"]
    prov = plan["provenance"]
    tag = prov_tag(prov)
    ev_on = plan["output"]["ev_enabled"]
    gap = plan["output"]["gap_text"]
    out = [f"character: {c['class']} {c['race']} level {c['level']} ({c['spec']}) "
           f"talents {c['talents']['spent']} spent, digest {c['talents']['digest']}",
           f"level curve: xp_to_next={plan['xp']['xp_to_next']:,.0f} "
           f"needed_to_{plan['xp']['max_level']}={plan['xp']['needed_to_max']:,.0f}",
           f"group_rate={plan['xp']['group_rate']} "
           f"elite_multiplier={plan['xp']['elite_multiplier']} "
           f"mob_level_rule={plan['xp']['mob_level_rule']} "
           f"elite_rule={plan['xp']['elite_rule']}",
           f"weights: {plan['weights']['class']}/{plan['weights']['spec']} "
           f"upTo={plan['weights']['band_up_to']} "
           f"implementation={plan['weights']['implementation']}",
           f"provenance: dump_id={prov['dump_id']} dump_date={prov['dump_date']} "
           f"{prov['label']}",
           f"dungeon set: floor={plan['dungeon_set']['floor']} "
           f"top={plan['dungeon_set']['top']} "
           f"max_players={plan['dungeon_set']['max_players']}; "
           f"{plan['totals']['spawn_rows']:,} spawn rows {tag}",
           "",
           "rank  map   name                          spawns  xp/run      xp/hour      travel  run"
           + (f"    loot EV g  weighted {tag}" if ev_on else f"  {tag}")]
    for l in plan["dungeons"]:
        base = (f"{l['rank']:>4}  {l['map']:<5} {l['name'][:28]:<28} "
                f"{l['spawn_rows']:>6}  {l['xp_per_run']:>10,.0f}  "
                f"{l['xp_per_hour']:>10,.0f}  {l['travel_minutes']:>6.1f}  "
                f"{l['run_minutes']:>5.1f}")
        if ev_on:
            base += f"  {l['loot_ev_gold']:>9.2f}  {l['weighted_ev']:>10.2f}"
        out.append(base + " " + tag)
    out.append("")
    if not ev_on:
        out.append(f"loot expectation (declared gap): {gap}")
    total = (f"total: xp per full clear of the set = "
             f"{plan['totals']['xp_per_full_clear_of_set']:,.0f} {tag}")
    if ev_on:
        total += (f"; loot EV = {plan['totals']['loot_ev_gold']:.2f} gold; "
                  f"weighted EV = {plan['totals']['weighted_ev']:.2f}")
    else:
        total += f"; loot expectation: {gap}"
    out.append(total)
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--params", default=str(DEFAULT_PARAMS))
    ap.add_argument("--json", action="store_true", help="print the plan as JSON")
    a = ap.parse_args(argv)
    try:
        params = load_params(a.params)
        plan = public_plan(build_plan(params))
    except Refusal as exc:
        if a.json:
            print(json.dumps(exc.doc(), sort_keys=True))
        else:
            print(f"dungeon_plan: {exc.code}: {exc.detail}", file=sys.stderr)
        return 3
    print(json.dumps(plan, sort_keys=True, indent=1) if a.json else text_plan(plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
