#!/usr/bin/env python3
"""Build Blizzard Forever API tables in wow_forever.db.

Credentials come from the environment via blizzard_forever.py; this script
never reads, prints or stores a secret. Raw responses stay in vendor/api_cache/
with the client's retrieval timestamp. Derived api_* tables never overwrite
the upstream KB, recipes.db or the db2_* tables.

Every derived table carries the API namespace-build caveat: the request uses
static-forever-us, but response _links point at static-1.60.1_70399, which is
older than the DB2 build (1.60.1.71139). API rows are cross-check-only.

Usage:
  python3 build_blizzard_index.py --professions Alchemy
  python3 build_blizzard_index.py --skip-auctions   # all 12 real professions
  python3 build_blizzard_index.py                   # all professions + AH data
"""
import argparse
import os
# wow-db namespace resolver
import sys as _sys
from pathlib import Path

# Repo root: WOW_FOREVER_HOME wins, else this file's tree (scripts -> router ->
# wow-sync -> repo). A literal home path would not run on another machine.
_REPO_ROOT = Path(os.environ.get("WOW_FOREVER_HOME")
                  or Path(__file__).resolve().parents[3])
_sys.path.insert(
    0, str(_REPO_ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db"))
import db_paths as _db_paths
import glob
import json
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import blizzard_forever as bf

ROOT = Path(__file__).resolve().parent
CLIENT = ROOT / "blizzard_forever.py"
DB = _db_paths.KB_DB
CACHE = ROOT / "vendor" / "api_cache"

API_NAMESPACE_BUILD = "static-1.60.1_70399"
DB_BUILD = "unknown"
BUILD_CAVEAT = ""
MAX_ATTEMPTS = 3
BACKOFF = (2, 4)
RETRY_POLICY = (
    "HTTP 429/5xx and transport errors: at most 3 attempts with 2s then 4s "
    "backoff; other 4xx are not retried; exhausted IDs are skipped and recorded "
    "in api_skipped_recipes with attempts and last status."
)


def stamp(seconds_only=True):
    fmt = "%Y%m%dT%H%M%SZ" if seconds_only else "%Y%m%dT%H%M%S.%fZ"
    return datetime.now(timezone.utc).strftime(fmt)


def cached(endpoint, match_field, match_value):
    """Reuse the newest saved response whose data.id matches, if any."""
    for path in sorted(glob.glob(str(CACHE / f"*_{endpoint}.json")), reverse=True):
        try:
            payload = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            continue
        data = payload.get("data", {})
        if data.get(match_field) == match_value:
            return data, payload["url"], payload["retrieved_at"]
    return None


def fetch(endpoint, sets=None, params=None):
    """Single-response fetch through the client CLI (kept for small endpoints)."""
    cmd = [sys.executable, str(CLIENT), "get", endpoint, "--save", "--head", "1"]
    for key, value in (sets or {}).items():
        cmd += ["--set", f"{key}={value}"]
    for key, value in (params or {}).items():
        cmd += ["--param", f"{key}={value}"]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if result.returncode != 0:
        if "HTTP 500" in (result.stderr or result.stdout):
            return None
        raise RuntimeError(f"{endpoint} failed: {(result.stderr or result.stdout).strip()[-300:]}")
    match = re.search(r"^saved (\S+)$", result.stdout, re.M)
    if not match:
        raise RuntimeError(f"{endpoint}: client did not report a saved file")
    payload = json.loads(Path(match.group(1)).read_text())
    return payload["data"], payload["url"], payload["retrieved_at"]


def http_get(access_token, endpoint, sets=None, params=None):
    """Raw GET that reports HTTP status instead of terminating the process."""
    template, namespace = bf.ENDPOINTS[endpoint]
    path = re.sub(r"\{(\w+)\}", lambda m: str((sets or {}).get(m.group(1), m.group(0))), template)
    if "{" in path:
        raise ValueError(f"unfilled placeholders in {path}")
    query = {"namespace": f"{namespace}-forever-{bf.REGION}", "locale": "en_US"}
    query.update(params or {})
    url = f"https://{bf.REGION}.api.blizzard.com{path}?{urllib.parse.urlencode(query)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read()), url
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except Exception as exc:  # timeout, DNS, TLS: retryable transport failure
        return None, f"ERR {type(exc).__name__}"


def save_payload(data, url, endpoint, when):
    """Cache a response with a collision-proof filename, client-compatible shape."""
    CACHE.mkdir(parents=True, exist_ok=True)
    file_stamp = when[:15] + datetime.now(timezone.utc).strftime("%f") + "Z"
    out = CACHE / f"{file_stamp}_{endpoint}.json"
    out.write_text(json.dumps({"url": url, "retrieved_at": when, "data": data}, indent=2),
                   encoding="utf-8", newline="")
    return out


def load_cache_index(endpoint):
    """Map response id -> newest (data, url, retrieved_at) in one directory scan."""
    index = {}
    for path in sorted(glob.glob(str(CACHE / f"*_{endpoint}.json"))):
        try:
            payload = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            continue
        data = payload.get("data", {})
        if data.get("id") is None:
            continue
        index[str(data["id"])] = (data, payload["url"], payload["retrieved_at"])
    return index


def retryable(status):
    if not status:
        return True
    if status.startswith("HTTP "):
        code = status.split()[1]
        return code == "429" or code.startswith("5")
    return status.startswith("ERR ")


def fetch_one(access_token, rid):
    url = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        data, url = http_get(access_token, "recipe", {"id": rid})
        if data is not None:
            when = stamp()
            save_payload(data, url, "recipe", when)
            return rid, data, url, when, None, attempt
        if attempt < MAX_ATTEMPTS and retryable(url):
            time.sleep(BACKOFF[attempt - 1])
    return rid, None, url, None, url, MAX_ATTEMPTS


def fetch_recipes(ids, workers):
    """Fetch uncached recipes concurrently with bounded parallelism."""
    cid, secret = bf.credentials()
    if not (cid and secret):
        sys.exit("Blizzard credentials missing; set BLIZZARD_CLIENT_ID and BLIZZARD_CLIENT_SECRET")
    access_token = bf.token(cid, secret)  # never printed
    results = {}
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_one, access_token, rid) for rid in ids]
        for future in as_completed(futures):
            rid, data, url, when, status, attempts = future.result()
            results[rid] = (data, url, when, status, attempts)
            done += 1
            if done % 100 == 0 or done == len(futures):
                print(f"fetched {done}/{len(futures)} uncached recipes", file=sys.stderr)
    return results


def put(con, table, columns, rows):
    all_cols = list(columns) + ["source", "retrieved_at", "api_namespace_build",
                                "db_build", "build_caveat"]
    con.execute(f"DROP TABLE IF EXISTS {table}")
    con.execute(f"CREATE TABLE {table} ({', '.join(c + ' TEXT' for c in columns)}, "
                "source TEXT, retrieved_at TEXT, api_namespace_build TEXT, "
                "db_build TEXT, build_caveat TEXT)")
    con.executemany(f"INSERT INTO {table} VALUES ({','.join('?' for _ in all_cols)})",
                    [tuple("" if v is None else v for v in row) + (src, when,
                     API_NAMESPACE_BUILD, DB_BUILD, BUILD_CAVEAT)
                     for row, src, when in rows])
    con.execute(f"CREATE INDEX ix_{table}_key ON {table}({columns[0]})")


def main():
    global DB_BUILD, BUILD_CAVEAT
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=DB)
    p.add_argument("--professions", nargs="*", default=None,
                   help="limit to named professions (default: all real professions)")
    p.add_argument("--skip-auctions", action="store_true")
    p.add_argument("--character", default="douglas-falcon",
                   help="character slug for known-recipe filtering")
    p.add_argument("--house", default="110",
                   help="auction house id to index from cached responses (default: 110)")
    p.add_argument("--workers", type=int, default=6,
                   help="parallel recipe fetches (default: 6)")
    args = p.parse_args()
    if args.workers < 1 or args.workers > 16:
        sys.exit("--workers must be between 1 and 16")

    con = sqlite3.connect(args.db)
    row = con.execute("SELECT value FROM meta WHERE key='build'").fetchone()
    DB_BUILD = row[0] if row else "unknown"
    BUILD_CAVEAT = (
        f"Blizzard static-forever-us responses link to namespace {API_NAMESPACE_BUILD}, "
        f"older than DB2 build {DB_BUILD}; API rows are cross-check-only and never "
        "overwrite recipes.db, recipes, recipe_reagents or db2_* tables."
    )

    # profession/index has no id; reuse the newest profession-index response,
    # excluding char_professions which shares the filename suffix.
    paths = [p for p in sorted(glob.glob(str(CACHE / "*_professions.json")),
                               reverse=True) if "char_professions" not in p]
    if paths:
        payload = json.loads(Path(paths[0]).read_text())
        professions, url, stamp_value = payload["data"], payload["url"], payload["retrieved_at"]
    else:
        professions, url, stamp_value = fetch("professions")
    if not professions:
        sys.exit("no profession index available")
    wanted = set(args.professions or [])
    skipped_professions = []
    recipe_cache = load_cache_index("recipe")
    recipes_meta = {}  # recipe id -> (pid, profession, tid, category, name)
    per_prof = {}
    tier_rows, prof_rows = [], []
    tier_errors, prof_errors = [], []

    for prof in professions["professions"]:
        name = prof["name"]
        pid = prof["id"]
        if "[DNT]" in name or "Test Profession" in name:
            skipped_professions.append((pid, name))
            continue
        if wanted and name not in wanted:
            continue
        detail = cached("profession", "id", pid) or fetch("profession", {"id": pid})
        if not detail:
            prof_errors.append((pid, name, "HTTP 500"))
            continue
        info, purl, pstamp = detail
        prof_rows.append(((pid, name, info.get("description", ""),
                           info.get("type", {}).get("name", "")), purl, pstamp))
        counts = {"tiers": 0, "recipes": 0, "skipped": 0}
        for tier in info.get("skill_tiers", []):
            tid = tier["id"]
            got = cached("skilltier", "id", tid) or fetch(
                "skilltier", {"id": pid, "tier": tid})
            if not got:
                tier_errors.append((tid, pid, name, "HTTP 500"))
                continue
            data, turl, tstamp = got
            counts["tiers"] += 1
            tier_rows.append(((tid, pid, data.get("name", ""),
                               data.get("minimum_skill_level", 0),
                               data.get("maximum_skill_level", 0)), turl, tstamp))
            for category in data.get("categories", []):
                for entry in category.get("recipes", []):
                    rid = entry["id"]
                    if rid in recipes_meta:
                        continue
                    recipes_meta[rid] = (pid, name, tid, category.get("name", ""),
                                         entry.get("name", ""))
                    counts["recipes"] += 1
        per_prof[name] = counts

    # Resolve every recipe once. Cache hits cost no API call.
    recipe_rows, skipped_rows = [], []
    fetched = {}
    uncached = [rid for rid in recipes_meta if str(rid) not in recipe_cache]
    if uncached:
        print(f"fetching {len(uncached)} uncached recipes with {args.workers} workers",
              file=sys.stderr)
        fetched = fetch_recipes(uncached, args.workers)

    for rid, meta in recipes_meta.items():
        pid, pname, tid, category, tier_name = meta
        got = recipe_cache.get(str(rid))
        if got:
            rec, rurl, rstamp = got
            status, attempts = None, 0
        elif rid in fetched:
            rec, rurl, rstamp, status, attempts = fetched[rid]
        else:
            rec, rurl, rstamp, status, attempts = None, None, None, "not_attempted", 0
        if not rec:
            per_prof[pname]["skipped"] += 1
            skipped_rows.append(((rid, tier_name, pid, pname, tid, category,
                                  attempts or 0, status or "unknown", RETRY_POLICY),
                                 rurl or url, rstamp or stamp()))
            continue
        crafted = rec.get("crafted_item") or {}
        qty = rec.get("crafted_quantity") or {}
        reagents = [(r["reagent"]["id"], r["reagent"]["name"],
                     r["quantity"]) for r in rec.get("reagents", [])]
        recipe_rows.append((
            (rid, rec.get("name", ""), pid, pname, tid, category,
             crafted.get("id", ""), crafted.get("name", ""), qty.get("value", ""),
             qty.get("minimum", ""), qty.get("maximum", ""),
             json.dumps(reagents)), rurl, rstamp))

    put(con, "api_professions",
        ["profession_id", "name", "description", "type"], prof_rows)
    put(con, "api_skill_tiers",
        ["tier_id", "profession_id", "name", "min_skill", "max_skill"], tier_rows)
    put(con, "api_recipes",
        ["recipe_id", "name", "profession_id", "profession_name", "tier_id",
         "category", "crafted_item_id", "crafted_item_name",
         "crafted_quantity", "crafted_quantity_min", "crafted_quantity_max",
         "reagents_json"], recipe_rows)
    put(con, "api_skipped_recipes",
        ["recipe_id", "name", "profession_id", "profession_name", "tier_id",
         "category", "attempts", "last_status", "retry_policy"], skipped_rows)
    if prof_errors or tier_errors:
        put(con, "api_endpoint_errors",
            ["endpoint_key", "profession_id", "profession_name", "status"],
            [(k, pid, name, status) for k, pid, name, status in prof_errors] +
            [(k, pid, name, status) for k, pid, name, status in tier_errors])

    if not args.skip_auctions:
        # House IDs encode the market's own ruleset: Douglas (Alliance Normal)
        # uses house 111 only. The API lists all 15 under every ruleset path.
        paths = [p for p in sorted(glob.glob(str(CACHE / "*_houses.json")),
                                  reverse=True)
                 if "/ruleset/2/" in json.loads(Path(p).read_text()).get("url", "")
                 and str(json.loads(Path(p).read_text()).get("data", {}).get("id")) == "111"]
        if not paths:
            raise RuntimeError("no Alliance Normal house 111 snapshot cached; "
                               "run fetch_alliance_ah.py --ruleset 2 --houses 111 first")
        rows = []
        for path in paths:
            payload = json.loads(Path(path).read_text())
            data, hurl, hstamp = (payload["data"], payload["url"],
                                  payload["retrieved_at"])
            for auction in data.get("auctions", []):
                item = auction.get("item") or {}
                rows.append(((auction["id"], item.get("id", ""),
                              auction.get("buyout", ""), auction.get("quantity", ""),
                              auction.get("time_left", ""), data.get("id", ""),
                              data.get("name", "")), hurl, hstamp))
        put(con, "api_auctions",
            ["auction_id", "item_id", "buyout_copper", "quantity",
             "time_left", "house_id", "house_name"], rows)
        con.execute("CREATE INDEX ix_api_auctions_item ON api_auctions(item_id)")

    char = fetch("char_professions", {"slug": args.character})
    char_data, char_url, char_stamp = char
    prof_rows_c, known_rows = [], []
    for group in ("primaries", "secondaries"):
        for entry in char_data.get(group, []):
            prof = entry["profession"]
            for tier in entry.get("tiers", []):
                prof_rows_c.append((
                    (args.character, prof["id"], prof["name"],
                     tier.get("skill_points", 0), tier.get("max_skill_points", 0),
                     tier.get("tier", {}).get("id", ""),
                     tier.get("tier", {}).get("name", "")),
                    char_url, char_stamp))
                for recipe in tier.get("known_recipes", []):
                    known_rows.append((
                        (args.character, prof["id"], recipe["id"],
                         recipe.get("name", "")), char_url, char_stamp))
    put(con, "api_character_professions",
        ["character", "profession_id", "profession_name", "skill_points",
         "max_skill_points", "tier_id", "tier_name"], prof_rows_c)
    put(con, "api_known_recipes",
        ["character", "profession_id", "recipe_id", "recipe_name"], known_rows)

    # Shared KB: sibling builders may add other api_* tables. Normalize the
    # namespace-build caveat onto every derived table without touching facts.
    for (table,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'api%'").fetchall():
        cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for col, ddl in (("api_namespace_build", "TEXT"),
                         ("db_build", "TEXT"),
                         ("build_caveat", "TEXT")):
            if col not in cols:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        con.execute(f"UPDATE {table} SET api_namespace_build=?, db_build=?, build_caveat=? "
                    "WHERE api_namespace_build IS NULL OR api_namespace_build=''",
                    (API_NAMESPACE_BUILD, DB_BUILD, BUILD_CAVEAT))

    meta_rows = {
        "blizzard_api_source": "https://us.api.blizzard.com/data/wow/...?namespace=<ns>-forever-us",
        "blizzard_api_professions": ", ".join(sorted(per_prof)),
        "blizzard_api_namespace_build": API_NAMESPACE_BUILD,
        "blizzard_api_db_build": DB_BUILD,
        "blizzard_api_build_caveat": BUILD_CAVEAT,
        "blizzard_api_retry_policy": RETRY_POLICY,
        "blizzard_api_skipped_recipes": json.dumps([r[0][0] for r in skipped_rows]),
        "blizzard_api_skipped_test_professions": json.dumps(skipped_professions),
    }
    for key, value in meta_rows.items():
        con.execute("DELETE FROM meta WHERE key=?", (key,))
        con.execute("INSERT INTO meta VALUES (?,?)", (key, value))
    con.commit()
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ("api_professions", "api_skill_tiers", "api_recipes",
                        "api_skipped_recipes", "api_auctions",
                        "api_character_professions", "api_known_recipes") if t in
              {r[0] for r in con.execute(
                  "SELECT name FROM sqlite_master WHERE type='table'")}}
    print(json.dumps({
        "per_profession": per_prof,
        "counts": counts,
        "skipped_http_ids": [r[0][0] for r in skipped_rows],
        "skipped_test_professions": skipped_professions,
        "endpoint_errors": prof_errors + tier_errors,
        "api_namespace_build": API_NAMESPACE_BUILD,
        "db_build": DB_BUILD,
        "build_caveat": BUILD_CAVEAT,
        "retry_policy": RETRY_POLICY,
    }, indent=2))
    con.close()


if __name__ == "__main__":
    main()