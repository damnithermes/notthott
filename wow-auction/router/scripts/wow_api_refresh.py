#!/usr/bin/env python3
"""Draft no-agent job: refresh Blizzard AH snapshots, character professions and TSM prices.

NOT SCHEDULED. Do not add to cron or Hermes cron until the owner explicitly
approves it. Do not change the existing wow-kb-refresh job (a4e06969e186).

Scope comes from ah_settings.py (CLI > WOW_AUCTION_* env > committed defaults):
region/faction/ruleset/house/cut for the market, character/professions for the
player. The legacy WOW_API_* variables are still honoured as aliases, so an
existing invocation keeps working; nothing here defaults to a named player.

Usage:
    python3 wow_api_refresh.py --dry-run    # plan + checks, no network/DB/log writes
    python3 wow_api_refresh.py --scope      # resolved scope + provenance, no network
    python3 wow_api_refresh.py              # live refresh (only after approval)

Credentials are read by blizzard_forever.py from BLIZZARD_CLIENT_ID /
BLIZZARD_CLIENT_SECRET (or WOW_CLIENT_ID / WOW_CLIENT_SECRET). This script
never reads, prints or logs a credential value.

Cadence and call-volume rationale:
/home/ian/.hermes/kanban/workspaces/t_933aa876/WOW-API-REFRESH-plan.md

State/log: ~/.hermes/scripts/state/wow_api_refresh.log
Exit codes: 0 ok, 2 usage, 3 refused (named code in JSON), 1 operational failure.
"""
import argparse
import ast
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import ah_settings

ROOT = Path(os.environ.get("WOW_FOREVER_HOME") or Path(__file__).resolve().parents[3]) \
    / "wow-sync/databases/recipes/recipe-db"
CLIENT = ROOT / "blizzard_forever.py"
BUILDER = ROOT / "build_blizzard_index.py"
TSM_DIR = Path.home() / ".hermes/skills/wow-forever/hud/scripts"
TSM_SCRIPT = TSM_DIR / "tsm_prices.py"
DB = ROOT / "vendor" / "wow_forever.db"
CACHE = ROOT / "vendor" / "api_cache"
LOG = Path(os.environ.get("WOW_AUCTION_STATE") or Path.home() / ".hermes/scripts/state") \
    / "wow_api_refresh.log"

SECRETISH = re.compile(
    r"(?i)(authorization|bearer|client_secret|client_id|access_token|token)\s*[:=]\s*\S+")


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe_tail(text, limit=300):
    """Trim subprocess output and scrub anything resembling a credential."""
    return SECRETISH.sub("<redacted>", (text or "").strip())[-limit:]


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp()} {msg}\n")


def run(cmd, timeout=240):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise ah_settings.Refusal(
            "subprocess_failed",
            f"exit {result.returncode}: {safe_tail(result.stderr or result.stdout)}")
    return result.stdout


def check_credentials():
    """Report only set/unset flags; never expose the values."""
    out = run([sys.executable, str(CLIENT), "creds"], timeout=30)
    flags = {}
    for line in out.splitlines():
        if ": " in line:
            key, value = line.split(": ", 1)
            flags[key.strip()] = value.strip()
    if flags.get("BLIZZARD_CLIENT_ID set") != "yes" or \
            flags.get("BLIZZARD_CLIENT_SECRET set") != "yes":
        raise ah_settings.Refusal(
            "missing_credentials",
            "Blizzard credentials not visible to tool processes; set them in the "
            "environment (values never printed here)")
    return "credentials present (flags only)"


def client_get(endpoint, sets=None):
    """Fetch one endpoint with --save; return (payload, saved path)."""
    cmd = [sys.executable, str(CLIENT), "get", endpoint, "--save", "--head", "1"]
    for key, value in (sets or {}).items():
        cmd += ["--set", f"{key}={value}"]
    out = run(cmd, timeout=300)
    match = re.search(r"^saved (\S+)$", out, re.M)
    if not match:
        raise ah_settings.Refusal(
            "api_failed", f"{endpoint}: client did not report a saved file")
    path = Path(match.group(1))
    return json.loads(path.read_text(encoding="utf-8")), path


def newest(pattern):
    hits = sorted(glob.glob(str(CACHE / pattern)), reverse=True)
    return Path(hits[0]) if hits else None


def tsm_module():
    if str(TSM_DIR) not in sys.path:
        sys.path.insert(0, str(TSM_DIR))
    import tsm_prices  # noqa: E402
    return tsm_prices


def refresh_tsm():
    """Respect TSM's once-per-update cache rule; no forced redownload.

    TSM CSV is deprecated as a price source (ah_cache.db is canonical, see
    wow-auction/AH-CONTRACT.md); this refresh is kept until the planner phase
    drops the last TSM consumer.
    """
    mod = tsm_module()
    rows = mod.load_rows(refresh=False)
    if not rows:
        raise ah_settings.Refusal("tsm_empty", "TSM CSV parsed to zero rows")
    age = datetime.fromtimestamp(mod.CACHE.stat().st_mtime, timezone.utc)
    updated = sorted({r.get("updatedAt", "") for r in rows if r.get("updatedAt")})
    return {"rows": len(rows), "cached_at": age.isoformat(timespec="seconds"),
            "updated": ",".join(updated[-2:])}


def live(cfg):
    notes = [check_credentials()]
    market = cfg["market"]
    player = cfg["player"]

    # Static index first: the builder reads the newest cached professions file.
    client_get("professions")

    # Validate the configured house against the ruleset index instead of trusting
    # a remembered id.
    _, index_path = client_get("auctions", {"id": market["ruleset"]})
    houses = json.loads(index_path.read_text(encoding="utf-8"))["data"].get("auctions", [])
    if not houses:
        raise ah_settings.Refusal(
            "unknown_ruleset", f"ruleset {market['ruleset']} returned no auction houses")
    if str(market["house"]) not in {str(h["id"]) for h in houses}:
        raise ah_settings.Refusal(
            "unknown_house",
            f"house {market['house']} not in ruleset {market['ruleset']} index")
    house = str(market["house"])

    ah, ah_path = client_get("houses", {"id": market["ruleset"], "house": house})
    commodity, co_path = client_get("commodities", {"id": market["ruleset"], "house": house})
    notes.append(f"AH {ah_settings.market_key(cfg)}: "
                 f"{len(ah['data'].get('auctions', []))} auctions, "
                 f"{len(commodity['data'].get('auctions', []))} commodities, "
                 f"snapshot {ah['retrieved_at']}")

    tsm = refresh_tsm()
    notes.append(f"TSM rows {tsm['rows']} updated {tsm['updated']} "
                 f"cached {tsm['cached_at']} (deprecated source)")

    cmd = [sys.executable, str(BUILDER), "--db", str(DB),
           "--character", player["character"]]
    if player["professions"]:
        cmd += ["--professions"] + player["professions"]
    counts = json.loads(run(cmd, timeout=900).strip())
    notes.append("built " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))

    # The builder fetches char_professions itself; report its saved snapshot.
    char_snap = newest("*_char_professions.json")
    if char_snap:
        saved = json.loads(char_snap.read_text(encoding="utf-8"))
        if f"/{player['character']}/professions" in saved.get("url", ""):
            body = saved["data"]
            notes.append(f"character {player['character']}: "
                         f"{len(body.get('primaries', []))} primaries, "
                         f"{len(body.get('secondaries', []))} secondaries, "
                         f"snapshot {saved['retrieved_at']}")
        else:
            notes.append(f"character {player['character']}: no snapshot for this "
                         "player in the cache (builder may have skipped it)")

    summary = "WOW API REFRESH ok | " + " | ".join(notes)
    log(summary)
    print(summary)
    return 0


def dry_run(cfg):
    """Validate the plan without network calls, DB writes, log writes or cron edits."""
    required = [CLIENT, BUILDER, TSM_SCRIPT, DB]
    for path in required:
        if not path.is_file():
            raise ah_settings.Refusal("missing_dependency", f"missing required file: {path}")
        if path.suffix == ".py":
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    flags = {}
    out = run([sys.executable, str(CLIENT), "creds"], timeout=30)
    for line in out.splitlines():
        if ": " in line:
            key, value = line.split(": ", 1)
            flags[key.strip()] = value.strip()
    cred_state = "yes" if (flags.get("BLIZZARD_CLIENT_ID set") == "yes" and
                           flags.get("BLIZZARD_CLIENT_SECRET set") == "yes") else "no"

    mod = tsm_module()
    tsm_cache = mod.CACHE
    if tsm_cache.exists():
        age_s = int(datetime.now(timezone.utc).timestamp() - tsm_cache.stat().st_mtime)
        tsm_action = "reuse" if age_s < mod.MAX_AGE else "download (stale cache)"
    else:
        tsm_action = "download (no cache)"

    ah_index = newest("*_auctions.json")
    house_count = "unknown"
    if ah_index:
        data = json.loads(ah_index.read_text(encoding="utf-8"))["data"]
        house_count = len(data.get("auctions", []))
    ah_snap = newest("*_houses.json")
    co_snap = newest("*_commodities.json")
    char_snap = newest("*_char_professions.json")
    market = cfg["market"]
    player = cfg["player"]

    planned = [
        f"scope: {ah_settings.label(cfg)} | market {ah_settings.market_key(cfg)} | "
        f"player {player['character']}",
        f"creds: flags-only check (credential values never printed) -> {cred_state}",
        "professions index -> refresh (1 call)",
        f"auctions index ruleset {market['ruleset']} -> refresh "
        f"(1 call, {house_count} houses discovered)",
        f"houses + commodities house {market['house']} -> refresh (2 calls)",
        f"char_professions slug {player['character']} -> builder fetch in build step (1 call)",
        f"TSM CSV -> {tsm_action} (0 or 1 call; deprecated price source)",
        f"build_blizzard_index.py --professions "
        f"{','.join(player['professions']) or '(all)'} -> cached responses reused, "
        f"{len(glob.glob(str(CACHE / '*_recipe.json')))} recipe files present",
        f"log append -> {LOG}",
    ]
    print("WOW API REFRESH DRY RUN OK")
    for line in planned:
        print("  " + line)
    print("  cached snapshots: houses=" +
          (json.loads(ah_snap.read_text(encoding="utf-8"))["retrieved_at"] if ah_snap else "none") +
          " commodities=" +
          (json.loads(co_snap.read_text(encoding="utf-8"))["retrieved_at"] if co_snap else "none") +
          " char=" +
          (json.loads(char_snap.read_text(encoding="utf-8"))["retrieved_at"] if char_snap else "none"))
    print("  no network calls, no DB writes, no log writes, no cron edits")
    return 0


def self_test():
    failures = []

    def check(label, condition, detail=""):
        if condition:
            print(f"  ok   {label}")
        else:
            failures.append(f"{label}{(': ' + detail) if detail else ''}")
            print(f"  FAIL {label}{(': ' + detail) if detail else ''}")

    cfg = ah_settings.resolve(settings_path=ah_settings.CANARY_SETTINGS, env={})
    check("canary house reaches the API path",
          ah_settings.endpoints(cfg)["auctions"]["houses"].endswith("/113"))
    check("canary player reaches the builder name",
          cfg["player"]["character"] == "canary-player")
    legacy = ah_settings.resolve(env={"WOW_API_HOUSE": "321",
                                      "WOW_AUCTION_SETTINGS": str(ah_settings.CANARY_SETTINGS)})
    check("legacy WOW_API_HOUSE alias resolves", legacy["market"]["house"] == 321)
    check("empty settings file refuses by name", _refusal(
        "missing_settings", lambda: ah_settings.resolve(settings_path="/nope.json", env={})))
    if failures:
        print(f"self-test FAILED: {len(failures)}")
        for line in failures:
            print(f"  - {line}")
        return 2
    print("self-test ok")
    return 0


def _refusal(code, fn):
    try:
        fn()
    except ah_settings.Refusal as exc:
        return exc.code == code
    except Exception:  # noqa: BLE001 - any other error is a failure
        return False
    return False


def main():
    parser = argparse.ArgumentParser(description=(__doc__ or "wow_api_refresh").splitlines()[0])
    ah_settings.add_arguments(parser)
    parser.add_argument("--dry-run", action="store_true",
                        help="validate plan and report volume without side effects")
    parser.add_argument("--self-test", action="store_true",
                        help="run the scope self-test and exit")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    try:
        cfg = ah_settings.resolve_from_args(args)
    except ah_settings.Refusal as exc:
        print(json.dumps({"ok": False, "refused": exc.code, "detail": exc.detail}, indent=2))
        return 3
    if args.scope:
        sys.stdout.write(ah_settings.scope_json(cfg))
        return 0
    try:
        return dry_run(cfg) if args.dry_run else live(cfg)
    except ah_settings.Refusal as exc:
        msg = f"WOW API REFRESH REFUSED: {exc.code}: {safe_tail(exc.detail)}"
        print(msg)
        if not args.dry_run:
            try:
                log(msg)
            except OSError:
                pass
        return 3
    except Exception as exc:  # noqa: BLE001 - an operational failure is exit 1
        msg = f"WOW API REFRESH FAILED: {type(exc).__name__}: {safe_tail(str(exc))}"
        print(msg)
        if not args.dry_run:
            try:
                log(msg)
            except OSError:
                pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
