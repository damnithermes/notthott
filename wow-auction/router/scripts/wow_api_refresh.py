#!/usr/bin/env python3
"""Draft no-agent job: refresh Blizzard AH snapshots, character professions and TSM prices.

NOT SCHEDULED. Do not add to cron or Hermes cron until the owner explicitly
approves it. Do not change the existing wow-kb-refresh job (a4e06969e186).

Usage:
    python3 wow_api_refresh.py --dry-run    # plan + checks, no network/DB/log writes
    python3 wow_api_refresh.py              # live refresh (only after approval)

Credentials are read by blizzard_forever.py from BLIZZARD_CLIENT_ID /
BLIZZARD_CLIENT_SECRET (or WOW_CLIENT_ID / WOW_CLIENT_SECRET). This script
never reads, prints or logs a credential value.

Optional env: WOW_API_RULESET (default 2, Alliance Normal PvE — Douglas Falcon's ruleset; never use ruleset 15 RP-PvP),
WOW_API_HOUSE (default 111, Alliance Normal; house IDs encode the market's real ruleset),
WOW_API_CHARACTER (default douglas-falcon),
WOW_API_PROFESSIONS (comma-separated, default Alchemy; empty = all).

Cadence and call-volume rationale:
/home/ian/.hermes/kanban/workspaces/t_933aa876/WOW-API-REFRESH-plan.md

State/log: ~/.hermes/scripts/state/wow_api_refresh.log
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

ROOT = Path("/home/ian/wow-forever/wow-sync/databases/recipes/recipe-db")
CLIENT = ROOT / "blizzard_forever.py"
BUILDER = ROOT / "build_blizzard_index.py"
TSM_DIR = Path("/home/ian/.hermes/skills/wow-forever/hud/scripts")
TSM_SCRIPT = TSM_DIR / "tsm_prices.py"
DB = ROOT / "vendor" / "wow_forever.db"
CACHE = ROOT / "vendor" / "api_cache"
LOG = Path("/home/ian/.hermes/scripts/state/wow_api_refresh.log")

RULESET = os.environ.get("WOW_API_RULESET", "2")
HOUSE = os.environ.get("WOW_API_HOUSE", "111")
CHARACTER = os.environ.get("WOW_API_CHARACTER", "douglas-falcon")
PROFESSIONS = [p.strip() for p in
               os.environ.get("WOW_API_PROFESSIONS", "Alchemy").split(",")
               if p.strip()]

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
        raise RuntimeError(f"exit {result.returncode}: "
                           f"{safe_tail(result.stderr or result.stdout)}")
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
        raise RuntimeError("Blizzard credentials not visible to tool processes; "
                           "set them in the environment (values never printed here)")
    return "credentials present (flags only)"


def client_get(endpoint, sets=None):
    """Fetch one endpoint with --save; return (payload, saved path)."""
    cmd = [sys.executable, str(CLIENT), "get", endpoint, "--save", "--head", "1"]
    for key, value in (sets or {}).items():
        cmd += ["--set", f"{key}={value}"]
    out = run(cmd, timeout=300)
    match = re.search(r"^saved (\S+)$", out, re.M)
    if not match:
        raise RuntimeError(f"{endpoint}: client did not report a saved file")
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
    """Respect TSM's once-per-update cache rule; no forced redownload."""
    mod = tsm_module()
    rows = mod.load_rows(refresh=False)
    if not rows:
        raise RuntimeError("TSM CSV parsed to zero rows")
    age = datetime.fromtimestamp(mod.CACHE.stat().st_mtime, timezone.utc)
    updated = sorted({r.get("updatedAt", "") for r in rows if r.get("updatedAt")})
    return {"rows": len(rows), "cached_at": age.isoformat(timespec="seconds"),
            "updated": ",".join(updated[-2:])}


def live():
    notes = [check_credentials()]

    # Static index first: the builder reads the newest cached professions file.
    client_get("professions")

    # Discover the current house for the ruleset instead of trusting a stale ID.
    _, index_path = client_get("auctions", {"id": RULESET})
    houses = json.loads(index_path.read_text(encoding="utf-8"))["data"].get("auctions", [])
    if not houses:
        raise RuntimeError(f"ruleset {RULESET} returned no auction houses")
    house = HOUSE or str(houses[0]["id"])
    if house not in {str(h["id"]) for h in houses}:
        raise RuntimeError(f"house {house} not in ruleset {RULESET} index")

    ah, ah_path = client_get("houses", {"id": RULESET, "house": house})
    commodity, co_path = client_get("commodities", {"id": RULESET, "house": house})
    notes.append(f"AH house {house}: {len(ah['data'].get('auctions', []))} auctions, "
                 f"{len(commodity['data'].get('auctions', []))} commodities, "
                 f"snapshot {ah['retrieved_at']}")

    tsm = refresh_tsm()
    notes.append(f"TSM rows {tsm['rows']} updated {tsm['updated']} "
                 f"cached {tsm['cached_at']}")

    cmd = [sys.executable, str(BUILDER), "--db", str(DB),
           "--character", CHARACTER]
    if PROFESSIONS:
        cmd += ["--professions"] + PROFESSIONS
    counts = json.loads(run(cmd, timeout=900).strip())
    notes.append("built " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))

    # The builder fetches char_professions itself; report its saved snapshot.
    char_snap = newest("*_char_professions.json")
    if char_snap:
        saved = json.loads(char_snap.read_text(encoding="utf-8"))
        if f"/{CHARACTER}/professions" in saved.get("url", ""):
            body = saved["data"]
            notes.append(f"character {CHARACTER}: "
                         f"{len(body.get('primaries', []))} primaries, "
                         f"{len(body.get('secondaries', []))} secondaries, "
                         f"snapshot {saved['retrieved_at']}")

    summary = "WOW API REFRESH ok | " + " | ".join(notes)
    log(summary)
    print(summary)
    return 0


def dry_run():
    """Validate the plan without network calls, DB writes, log writes or cron edits."""
    required = [CLIENT, BUILDER, TSM_SCRIPT, DB]
    for path in required:
        if not path.is_file():
            raise RuntimeError(f"missing required file: {path}")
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

    planned = [
        f"creds: flags-only check (credential values never printed) -> {cred_state}",
        f"professions index -> refresh (1 call)",
        f"auctions index ruleset {RULESET} -> refresh (1 call, {house_count} houses discovered)",
        f"houses + commodities house {HOUSE or 'first in index'} -> refresh (2 calls)",
        f"char_professions slug {CHARACTER} -> builder fetch in build step (1 call)",
        f"TSM CSV -> {tsm_action} (0 or 1 call)",
        f"build_blizzard_index.py --professions "
        f"{','.join(PROFESSIONS) or '(all)'} -> cached responses reused, "
        f"{len(glob.glob(str(CACHE / '*_recipe.json')))} recipe files present",
        f"log append -> {LOG}",
    ]
    print("WOW API REFRESH DRY RUN OK")
    for line in planned:
        print("  " + line)
    print("  cached snapshots: houses=" +
          (json.loads(ah_snap.read_text())["retrieved_at"] if ah_snap else "none") +
          " commodities=" +
          (json.loads(co_snap.read_text())["retrieved_at"] if co_snap else "none") +
          " char=" +
          (json.loads(char_snap.read_text())["retrieved_at"] if char_snap else "none"))
    print("  no network calls, no DB writes, no log writes, no cron edits")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dry-run", action="store_true",
                   help="validate plan and report volume without side effects")
    args = p.parse_args()
    try:
        return dry_run() if args.dry_run else live()
    except Exception as exc:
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
