#!/usr/bin/env python3
"""ah_settings.py — the one settings/param layer for the wow-auction tools.

Two scopes, never constants:

  market  region, faction, ruleset (API id + display name), house, realm, cut
  player  character slug, professions (per-account OAuth state)
  spend   budget_g

Resolution is per field, first non-empty source wins:

  CLI flag > WOW_AUCTION_* env > legacy WOW_API_* env > settings file

The settings file defaults to wow-auction/router/settings/defaults.json, the
committed defaults for the operator's character. A missing file is a refusal,
never a silent fallback: this module holds no built-in identity, market or
budget value. Every resolved field records where it came from, because a
market number without a source is not a number.

Exit codes (CLI): 0 ok, 2 usage, 3 refused (named code in JSON).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(os.environ.get("WOW_FOREVER_HOME") or Path(__file__).resolve().parents[3])
DB_NS = ROOT / "wow-sync/databases/recipes/wow-forever-db"
TOOLS_NS = DB_NS.parent / "recipe-db"
DEFAULT_SETTINGS = ROOT / "wow-auction/router/settings/defaults.json"
CANARY_SETTINGS = ROOT / "testing/fixtures/auction-settings/settings-canary.json"
SCHEMA = "wow-auction-settings/1"

FACTIONS = ("Alliance", "Horde")
CHARACTER_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

# dotted field -> (primary env names, legacy env aliases)
FIELDS = {
    "market.region": (("WOW_AUCTION_REGION",), ()),
    "market.faction": (("WOW_AUCTION_FACTION",), ()),
    "market.ruleset": (("WOW_AUCTION_RULESET",), ("WOW_API_RULESET",)),
    "market.ruleset_name": (("WOW_AUCTION_RULESET_NAME",), ()),
    "market.house": (("WOW_AUCTION_HOUSE",), ("WOW_API_HOUSE",)),
    "market.realm": (("WOW_AUCTION_REALM",), ()),
    "market.cut": (("WOW_AUCTION_CUT",), ()),
    "player.character": (("WOW_AUCTION_CHARACTER",), ("WOW_API_CHARACTER",)),
    "player.professions": (("WOW_AUCTION_PROFESSIONS",), ("WOW_API_PROFESSIONS",)),
    "budget_g": (("WOW_AUCTION_BUDGET_G",), ()),
}
REQUIRED_FIELDS = (
    "market.region", "market.faction", "market.ruleset", "market.house",
    "market.cut", "player.character", "player.professions", "budget_g",
)
OPTIONAL_FIELDS = ("market.ruleset_name", "market.realm")

# Columns the readers rely on. recipe_reagents carries item_name; a build that
# renames it to name used to surface as an OperationalError traceback mid-run.
REQUIRED_COLUMNS = {
    "recipes": {"spell_id", "name", "profession", "output_item_id",
                "output_item_name", "output_count", "cooldown_ms"},
    "recipe_reagents": {"spell_id", "slot", "item_id", "item_name", "count"},
    "items": {"id", "name"},
}


class Refusal(Exception):
    """A named refusal: the tool cannot run on this input, and says why."""

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


# ------------------------------------------------------------------ loading
def _settings_path(settings_path, env):
    return Path(settings_path or env.get("WOW_AUCTION_SETTINGS") or DEFAULT_SETTINGS)


def _unknown_keys(container, known):
    return [f"unknown key {key!r}" for key in container
            if key not in known and not str(key).startswith("_")]


def load_file(settings_path):
    """Read a settings JSON file. Returns (doc, path, warnings)."""
    path = Path(settings_path)
    if not path.is_file():
        raise Refusal("missing_settings", f"no settings file at {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise Refusal("missing_settings", f"cannot read {path}: {exc}")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refusal("settings_corrupt", f"{path} is not JSON: {exc}")
    if not isinstance(doc, dict):
        raise Refusal("settings_shape", f"{path} must hold a JSON object")
    if doc.get("schema") not in (None, SCHEMA):
        raise Refusal("settings_shape",
                      f"{path} declares schema {doc.get('schema')!r}, expected {SCHEMA!r}")
    warnings = _unknown_keys(doc, {"schema", "market", "player", "budget_g"})
    for section, known in (("market", {"region", "faction", "ruleset", "ruleset_name",
                                       "house", "realm", "cut"}),
                           ("player", {"character", "professions"})):
        value = doc.get(section)
        if not isinstance(value, dict):
            raise Refusal("settings_shape", f"{path}: {section} must be an object")
        warnings.extend(f"{section}.{w}" for w in _unknown_keys(value, known))
    return doc, path, warnings


def _file_value(doc, field):
    if "." in field:
        section, key = field.split(".", 1)
        container = doc.get(section)
        if isinstance(container, dict) and key in container:
            return container[key]
        return None
    return doc.get(field)


# --------------------------------------------------------------- validation
def _as_int(value, field, origin):
    if isinstance(value, bool) or value is None:
        raise Refusal("settings_shape", f"{field} must be an integer, got {value!r}")
    if isinstance(value, int):
        return value
    if origin != "file" and isinstance(value, str):
        text = value.strip()
        if text.lstrip("+-").isdigit():
            return int(text)
    raise Refusal("settings_shape", f"{field} must be an integer, got {value!r}")


def _as_float(value, field, origin):
    if isinstance(value, bool) or value is None:
        raise Refusal("settings_shape", f"{field} must be a number, got {value!r}")
    if isinstance(value, (int, float)):
        return float(value)
    if origin != "file" and isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            pass
    raise Refusal("settings_shape", f"{field} must be a number, got {value!r}")


def _as_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise Refusal("settings_shape", f"{field} must be a non-empty string, got {value!r}")
    return value.strip()


def _as_professions(value, field, origin):
    if isinstance(value, str) and origin != "file":
        value = [part.strip() for part in value.split(",")]
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise Refusal("bad_professions", f"{field} must be a list of profession names, got {value!r}")
    return [v.strip() for v in value]


def validate(values, sources):
    """Type and range checks after the three layers are merged."""
    cfg: dict = {"market": {}, "player": {}}
    for field in REQUIRED_FIELDS:
        if values.get(field) in (None, ""):
            raise Refusal("settings_incomplete",
                          f"no value for {field} (settings file, WOW_AUCTION_* env or CLI)")
    origin = {field: ("file" if src == "file" else "override")
              for field, src in sources.items()}

    cfg["market"]["region"] = _as_text(values["market.region"], "market.region").casefold()
    faction = _as_text(values["market.faction"], "market.faction")
    canonical = next((f for f in FACTIONS if f.casefold() == faction.casefold()), None)
    if canonical is None:
        raise Refusal("unknown_faction",
                      f"market.faction {faction!r} is not one of {', '.join(FACTIONS)}")
    cfg["market"]["faction"] = canonical
    cfg["market"]["ruleset"] = _as_int(values["market.ruleset"], "market.ruleset",
                                        origin["market.ruleset"])
    if cfg["market"]["ruleset"] <= 0:
        raise Refusal("bad_ruleset",
                      f"market.ruleset must be a positive API ruleset id, got {cfg['market']['ruleset']}")
    cfg["market"]["house"] = _as_int(values["market.house"], "market.house",
                                      origin["market.house"])
    if cfg["market"]["house"] <= 0:
        raise Refusal("bad_house", f"market.house must be a positive id, got {cfg['market']['house']}")
    cfg["market"]["cut"] = _as_float(values["market.cut"], "market.cut", origin["market.cut"])
    if not 0.0 <= cfg["market"]["cut"] < 0.5:
        raise Refusal("bad_cut",
                      f"market.cut must be in [0, 0.5), got {cfg['market']['cut']}")

    cfg["player"]["character"] = _as_text(values["player.character"],
                                          "player.character").casefold()
    if not CHARACTER_SLUG.match(cfg["player"]["character"]):
        raise Refusal("bad_character",
                      "player.character must be a lowercase slug such as "
                      f"'canary-player', got {values['player.character']!r}")
    cfg["player"]["professions"] = _as_professions(values["player.professions"],
                                                   "player.professions",
                                                   origin["player.professions"])

    cfg["budget_g"] = _as_float(values["budget_g"], "budget_g", origin["budget_g"])
    if cfg["budget_g"] < 0:
        raise Refusal("bad_budget", f"budget_g must be >= 0, got {cfg['budget_g']}")
    cfg["budget_copper"] = int(round(cfg["budget_g"] * 10000))

    name = values.get("market.ruleset_name")
    cfg["market"]["ruleset_name"] = _as_text(name, "market.ruleset_name") if name else None
    realm = values.get("market.realm")
    cfg["market"]["realm"] = _as_text(realm, "market.realm") if realm else None
    return cfg


# ---------------------------------------------------------------- resolving
def resolve(cli=None, env=None, settings_path=None):
    """Resolve the market/player scope. Raises Refusal with a named code."""
    env = dict(os.environ if env is None else env)
    path = _settings_path(settings_path, env)
    doc, file_path, warnings = load_file(path)

    values, sources = {}, {}
    for field, (primary, legacy) in FIELDS.items():
        env_name = next((name for name in primary if env.get(name) not in (None, "")), None)
        if env_name is None:
            env_name = next((name for name in legacy if env.get(name) not in (None, "")), None)
        if env_name is not None:
            values[field] = env[env_name]
            sources[field] = f"env:{env_name}"
    for field in FIELDS:
        if field not in values:
            value = _file_value(doc, field)
            if value is not None:
                values[field] = value
                sources[field] = "file"
    for field, value in (cli or {}).items():
        if value is not None:
            values[field] = value
            sources[field] = "cli"

    cfg = validate(values, sources)
    cfg["ok"] = True
    cfg["schema"] = SCHEMA
    cfg["sources"] = {field: sources.get(field) for field in FIELDS}
    cfg["warnings"] = warnings
    cfg["settings_file"] = {
        "path": str(file_path),
        "sha256": hashlib.sha256(file_path.read_bytes()).hexdigest(),
    }
    return cfg


# ------------------------------------------------------------------ surface
def market_key(cfg):
    """Stable market identity: region:faction:ruleset:house."""
    market = cfg["market"]
    return f"{market['region']}:{market['faction'].casefold()}:{market['ruleset']}:{market['house']}"


def label(cfg):
    market = cfg["market"]
    ruleset = market.get("ruleset_name") or f"ruleset {market['ruleset']}"
    return f"{market['faction']} {ruleset} house {market['house']} ({market['region']})"


def endpoints(cfg):
    """The Blizzard endpoints for this scope, as path-only strings."""
    market = cfg["market"]
    base = f"/data/wow/ruleset/{market['ruleset']}/auctions/{market['house']}"
    return {
        "auctions": {"houses": base, "commodities": base + "/commodities"},
        "professions": f"/profile/wow/character/{cfg['player']['character']}/professions",
    }


def scope_json(cfg):
    return json.dumps(cfg, indent=2, sort_keys=True) + "\n"


def load_db_paths(ns=None):
    """Load `db_paths` from the wow-forever-db namespace by explicit path.

    The DB tree is gitignored, so a fresh checkout has no `db_paths` module. A
    bare `import db_paths` used to surface as a ModuleNotFoundError traceback
    mid-run; now the missing tree refuses `missing_dependency` instead.
    """
    import importlib.util

    ns = Path(ns) if ns is not None else DB_NS
    module_path = ns / "db_paths.py"
    if not module_path.is_file():
        raise Refusal(
            "missing_dependency",
            f"missing {module_path}; bootstrap the wow-forever-db tree "
            "(wow-sync router) before running auction tools")
    spec = importlib.util.spec_from_file_location("db_paths", module_path)
    if spec is None or spec.loader is None:
        raise Refusal("missing_dependency",
                      f"cannot load {module_path} as a Python module")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - any load failure is a named refusal
        raise Refusal(
            "missing_dependency",
            f"cannot import {module_path}: {type(exc).__name__}: {exc}") from exc
    return module


def db_paths_module():
    return load_db_paths()


def kb_db():
    return Path(db_paths_module().KB_DB)


def ah_db():
    return Path(db_paths_module().AH_DB)


def tools_dir():
    return TOOLS_NS


def cache_dir():
    """Dated Blizzard API snapshots (provenance archive for the KB build)."""
    override = os.environ.get("WOW_AUCTION_CACHE_DIR")
    return Path(override) if override else TOOLS_NS / "vendor" / "api_cache"


def check_kb_schema(con):
    """Refuse `refused_schema` when the KB index drifted under the readers."""
    for table, required in REQUIRED_COLUMNS.items():
        exists = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            raise Refusal("refused_schema", f"KB index has no {table} table")
        columns = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        missing = sorted(required - columns)
        if missing:
            raise Refusal(
                "refused_schema",
                f"KB {table} misses {', '.join(missing)}; recipe_reagents uses "
                "item_name, not name (schema drift)")
    return True


# ---------------------------------------------------------------------- CLI
def add_arguments(parser):
    group = parser.add_argument_group(
        "scope", "defaults: wow-auction/router/settings/defaults.json "
                 "(CLI > WOW_AUCTION_* env > file)")
    group.add_argument("--settings", metavar="PATH",
                       help="settings JSON (default: committed defaults or $WOW_AUCTION_SETTINGS)")
    group.add_argument("--region", help="market region (default from settings)")
    group.add_argument("--faction", help="market faction (Alliance or Horde)")
    group.add_argument("--ruleset", type=int, metavar="ID", help="Blizzard API ruleset id")
    group.add_argument("--ruleset-name", help="ruleset display name (Normal, Hardcore, ...)")
    group.add_argument("--house", type=int, help="auction house id")
    group.add_argument("--realm", help="realm label (optional; Forever houses are realm-agnostic)")
    group.add_argument("--cut", type=float, help="auction house cut fraction, [0, 0.5)")
    group.add_argument("--budget-g", type=float, dest="budget_g", help="spend budget in gold")
    group.add_argument("--character", help="player slug for profile scope")
    group.add_argument("--professions", nargs="+", metavar="PROF",
                       help="professions to screen (default from settings)")
    group.add_argument("--scope", action="store_true",
                       help="print the resolved scope with provenance and exit 0")
    return parser


def cli_overrides(args):
    mapping = {
        "market.region": args.region,
        "market.faction": args.faction,
        "market.ruleset": args.ruleset,
        "market.ruleset_name": getattr(args, "ruleset_name", None),
        "market.house": args.house,
        "market.realm": getattr(args, "realm", None),
        "market.cut": args.cut,
        "player.character": args.character,
        "player.professions": getattr(args, "professions", None),
        "budget_g": getattr(args, "budget_g", None),
    }
    return {field: value for field, value in mapping.items() if value is not None}


def resolve_from_args(args, env=None):
    return resolve(cli=cli_overrides(args), env=env, settings_path=args.settings)


# ------------------------------------------------------------------ testing
def self_test():
    """Pure checks: precedence, provenance, every refusal, and the negative
    control that re-adds the old recipe_reagents.name shape (must refuse)."""
    import tempfile

    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    def refusal(code, fn):
        try:
            fn()
        except Refusal as exc:
            return exc.code == code
        except Exception:  # noqa: BLE001 - any other error is a failure
            return False
        return False

    # committed defaults: valid, file-sourced, and the operator's committed choice
    cfg = resolve(env={})
    defaults_doc = json.loads(DEFAULT_SETTINGS.read_text(encoding="utf-8"))
    check("committed defaults resolve", cfg["ok"] is True)
    check("committed defaults match the settings file",
          cfg["player"]["character"] == defaults_doc["player"]["character"],
          cfg["player"]["character"])
    check("committed defaults are file-sourced",
          cfg["sources"]["market.house"] == "file", str(cfg["sources"]["market.house"]))
    check("committed defaults keep the file's house id",
          cfg["market"]["house"] == defaults_doc["market"]["house"], str(cfg["market"]["house"]))
    check("committed defaults keep the file's cut",
          cfg["market"]["cut"] == defaults_doc["market"]["cut"])
    check("committed settings file is hashed", len(cfg["settings_file"]["sha256"]) == 64)

    # canary fixture: nothing about the operator survives a different input
    canary = resolve(settings_path=CANARY_SETTINGS, env={})
    check("canary player replaces the default", canary["player"]["character"] == "canary-player")
    check("canary house replaces the default", canary["market"]["house"] == 113)
    check("canary endpoints follow the scope",
          endpoints(canary)["auctions"]["houses"] == "/data/wow/ruleset/2/auctions/113",
          endpoints(canary)["auctions"]["houses"])
    check("canary professions endpoint follows the player",
          endpoints(canary)["professions"] ==
          "/profile/wow/character/canary-player/professions")
    check("market key is deterministic", market_key(canary) == "us:horde:2:113", market_key(canary))

    # precedence: CLI > WOW_AUCTION_* > legacy WOW_API_* > file
    env = {"WOW_AUCTION_SETTINGS": str(CANARY_SETTINGS), "WOW_AUCTION_HOUSE": "444",
           "WOW_API_HOUSE": "555"}
    cfg = resolve(cli={"market.house": 999}, env=env)
    check("cli beats env", cfg["market"]["house"] == 999 and
          cfg["sources"]["market.house"] == "cli", str(cfg["sources"]["market.house"]))
    cfg = resolve(env=env)
    check("primary env beats legacy env", cfg["market"]["house"] == 444, str(cfg["market"]["house"]))
    cfg = resolve(env={"WOW_AUCTION_SETTINGS": str(CANARY_SETTINGS), "WOW_API_HOUSE": "555"})
    check("legacy env alias still honoured", cfg["market"]["house"] == 555, str(cfg["market"]["house"]))
    cfg = resolve(env={"WOW_AUCTION_SETTINGS": str(CANARY_SETTINGS),
                       "WOW_API_CHARACTER": "legacy-player"})
    check("legacy character alias", cfg["player"]["character"] == "legacy-player")
    cfg = resolve(env={"WOW_AUCTION_SETTINGS": str(CANARY_SETTINGS),
                       "WOW_AUCTION_PROFESSIONS": "Alchemy, Enchanting"})
    check("env professions split on comma",
          cfg["player"]["professions"] == ["Alchemy", "Enchanting"], str(cfg["player"]["professions"]))

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        def write(name, payload):
            path = tmp / name
            path.write_text(payload if isinstance(payload, str) else json.dumps(payload),
                            encoding="utf-8", newline="")
            return path

        missing = tmp / "absent.json"
        check("missing settings refuses",
              refusal("missing_settings", lambda: resolve(settings_path=missing, env={})))
        corrupt = write("corrupt.json", "{oops")
        check("corrupt settings refuses",
              refusal("settings_corrupt", lambda: resolve(settings_path=corrupt, env={})))
        base = json.loads(CANARY_SETTINGS.read_text(encoding="utf-8"))
        no_house = json.loads(json.dumps(base))
        del no_house["market"]["house"]
        path = write("no-house.json", no_house)
        check("missing market.house refuses settings_incomplete",
              refusal("settings_incomplete", lambda: resolve(settings_path=path, env={})))
        string_house = json.loads(json.dumps(base))
        string_house["market"]["house"] = "113"
        path = write("string-house.json", string_house)
        check("string house in the file refuses settings_shape",
              refusal("settings_shape", lambda: resolve(settings_path=path, env={})))
        bool_house = json.loads(json.dumps(base))
        bool_house["market"]["house"] = True
        path = write("bool-house.json", bool_house)
        check("boolean house refuses settings_shape",
              refusal("settings_shape", lambda: resolve(settings_path=path, env={})))
        zero_house = json.loads(json.dumps(base))
        zero_house["market"]["house"] = 0
        path = write("zero-house.json", zero_house)
        check("zero house refuses bad_house",
              refusal("bad_house", lambda: resolve(settings_path=path, env={})))
        bad_cut = json.loads(json.dumps(base))
        bad_cut["market"]["cut"] = 0.9
        path = write("bad-cut.json", bad_cut)
        check("cut >= 0.5 refuses bad_cut",
              refusal("bad_cut", lambda: resolve(settings_path=path, env={})))
        bad_faction = json.loads(json.dumps(base))
        bad_faction["market"]["faction"] = "Pirate"
        path = write("bad-faction.json", bad_faction)
        check("unknown faction refuses",
              refusal("unknown_faction", lambda: resolve(settings_path=path, env={})))
        bad_char = json.loads(json.dumps(base))
        bad_char["player"]["character"] = "Not A Slug"
        path = write("bad-character.json", bad_char)
        check("non-slug character refuses bad_character",
              refusal("bad_character", lambda: resolve(settings_path=path, env={})))
        bad_profs = json.loads(json.dumps(base))
        bad_profs["player"]["professions"] = "Alchemy"
        path = write("bad-professions.json", bad_profs)
        check("string professions in the file refuses bad_professions",
              refusal("bad_professions", lambda: resolve(settings_path=path, env={})))
        bad_budget = json.loads(json.dumps(base))
        bad_budget["budget_g"] = -1
        path = write("bad-budget.json", bad_budget)
        check("negative budget refuses bad_budget",
              refusal("bad_budget", lambda: resolve(settings_path=path, env={})))
        typo = json.loads(json.dumps(base))
        typo["market"]["houseid"] = 1
        path = write("typo.json", typo)
        cfg = resolve(settings_path=path, env={})
        check("unknown key is a warning, not a refusal",
              any("market.unknown key 'houseid'" in warning for warning in cfg["warnings"]),
              str(cfg["warnings"]))

    # negative control: the recipe_reagents schema drift that used to crash.
    good = sqlite3.connect(":memory:")
    good.execute("CREATE TABLE recipes (spell_id INTEGER, name TEXT, profession TEXT, "
                 "output_item_id INTEGER, output_item_name TEXT, output_count INTEGER, "
                 "cooldown_ms INTEGER)")
    good.execute("CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, "
                 "item_id INTEGER, item_name TEXT, count INTEGER)")
    good.execute("CREATE TABLE items (id INTEGER, name TEXT)")
    check("current KB schema passes", check_kb_schema(good) is True)
    old = sqlite3.connect(":memory:")
    old.execute("CREATE TABLE recipes (spell_id INTEGER, name TEXT, profession TEXT, "
                "output_item_id INTEGER, output_item_name TEXT, output_count INTEGER, "
                "cooldown_ms INTEGER)")
    old.execute("CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, "
                "item_id INTEGER, name TEXT, count INTEGER)")
    old.execute("CREATE TABLE items (id INTEGER, name TEXT)")
    check("planted recipe_reagents.name refuses refused_schema",
          refusal("refused_schema", lambda: check_kb_schema(old)))

    # negative control: the gitignored DB tree used to crash with a bare
    # ModuleNotFoundError. A missing or broken db_paths must refuse by name.
    with tempfile.TemporaryDirectory() as tmp:
        empty = Path(tmp) / "nodb"
        empty.mkdir()
        check("missing db namespace refuses missing_dependency",
              refusal("missing_dependency", lambda: load_db_paths(empty)))
        broken = Path(tmp) / "broken"
        broken.mkdir()
        (broken / "db_paths.py").write_text("raise RuntimeError('unusable')\n",
                                            encoding="utf-8", newline="")
        check("unloadable db_paths refuses missing_dependency",
              refusal("missing_dependency", lambda: load_db_paths(broken)))
    if (DB_NS / "db_paths.py").is_file():
        check("live db namespace loads", kb_db().is_file() and ah_db().is_file(),
              f"{kb_db()} / {ah_db()}")

    # determinism: two resolutions of the same inputs are byte-identical
    check("scope json is deterministic",
          scope_json(resolve(env={})) == scope_json(resolve(env={})))

    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "ah_settings").splitlines()[0])
    add_arguments(parser)
    parser.add_argument("--self-test", action="store_true",
                        help="run the settings self-test and exit")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        cfg = resolve_from_args(args)
    except Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3
    sys.stdout.write(scope_json(cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
