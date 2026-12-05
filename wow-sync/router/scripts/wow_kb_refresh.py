#!/usr/bin/env python3
"""No-agent cron job: keep gBlaku/wow-forever-kb current and validate it.

Silent (empty stdout) when nothing changed. Prints a short report only when
the upstream DB changes or a check fails. Uses only the stdlib.

State: ~/.hermes/scripts/state/wow_kb_refresh.json
Target: /home/ian/notthott/wow-sync/databases/recipes/recipe-db/vendor/wow_forever.db
Override URL with WOW_KB_URL for testing.

`--force` bypasses the unchanged-markers short circuit. The healing table uses it
when a stamp is past its window: a forced run re-checks upstream, and when the
bytes are unchanged it re-stamps the provenance with a fresh `checked_at` instead
of doing nothing. A refresh that leaves the stamp alone cannot prove it ran.
"""
import hashlib
# wow-db namespace resolver
import os
import sys as _sys
from pathlib import Path

# Repo root: NOTTHOTT_HOME wins, else this file's tree (scripts -> router ->
# wow-sync -> repo).
_REPO_ROOT = Path(os.environ.get("NOTTHOTT_HOME")
                  or Path(__file__).resolve().parents[3])
_sys.path.insert(
    0, str(_REPO_ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db"))
import db_paths as _db_paths
import json
import sqlite3
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone

URL = os.environ.get("WOW_KB_URL", "https://gblaku.github.io/wow-forever-kb/wow_forever.db")
ROOT = _REPO_ROOT / "wow-sync/databases/recipes/recipe-db"
TARGET = _db_paths.KB_DB
PREV = TARGET.with_suffix(".db.prev")
STATE = Path(os.environ.get(
    "WOW_KB_STATE",
    str(Path.home() / ".hermes/scripts/state/wow_kb_refresh.json")))
LOG = STATE.with_name("wow_kb_refresh.log")
RECIPE_TOOL = ROOT / "recipe_tool.py"
RECIPE_INDEX = ROOT / "build_recipe_index.py"
REFERENCE_INDEX = ROOT / "build_reference_tables.py"
# The client-build watcher rides this tick. It owns no schedule: it probes the
# CDN, writes a change report, and rebuilds the read model to a staged path that
# is promoted only when every gate is green. Silent when the served build is the
# current one, which is the normal case.
CLIENT_BUILD = _REPO_ROOT / "wow-sync/router/scripts/client_build_promote.py"
EXPECTED_TABLES = {"items", "quests", "npcs", "item_sources", "meta"}


def client_build_lines():
    """Output of the build watcher, or one line saying why it could not run.

    Runs after the KB swap so a tick where upstream moves to the new build can
    promote in the same pass: the read model still serves the old build, the
    probe reports the new one, and the KB now agrees. A watcher failure is
    reported once and never fails the KB refresh — one job, two duties, and the
    refresh must not go red because Battle.net blinked.
    """
    if not CLIENT_BUILD.is_file():
        return []
    try:
        run = subprocess.run([sys.executable, str(CLIENT_BUILD)],
                             capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        return [f"client build watcher failed: {type(exc).__name__}: {exc}"]
    output = (run.stdout or "").strip()
    if run.returncode in (0, 10):
        return [line for line in output.splitlines() if line.strip()]
    detail = (run.stderr or output).strip().splitlines()
    return [f"client build watcher exit {run.returncode}: "
            f"{(detail[-1] if detail else 'no output')[:300]}"]


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{stamp()} {msg}\n")


def markers():
    req = urllib.request.Request(URL, method="HEAD")
    with urllib.request.urlopen(req, timeout=60) as r:
        return {
            "last_modified": r.headers.get("Last-Modified", ""),
            "etag": r.headers.get("ETag", ""),
            "url": URL,
        }


def validate(path):
    """Return (build, counts) or raise with a clear reason."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        result = con.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"sqlite integrity_check: {result}")
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        missing = EXPECTED_TABLES - tables
        if missing:
            raise RuntimeError(f"missing tables: {sorted(missing)}")
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in sorted(EXPECTED_TABLES)}
        for table in ("items", "quests", "npcs", "item_sources"):
            if counts[table] == 0:
                raise RuntimeError(f"table {table} is empty")
        row = con.execute("SELECT value FROM meta WHERE key='build'").fetchone()
        build = row[0] if row else "unknown"
        return build, counts
    finally:
        con.close()


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_provenance(build, digest, counts):
    """Record which upstream build we last checked, and when.

    The healing table reads this to prove a stamp is fresh, so a forced run
    that finds the bytes unchanged still writes it: "checked just now" is a
    different fact from "not looked at".

    `sha256` is the upstream file we downloaded; `source_sha256` is the file we
    serve after the local rebuild (recipes, reference tables), which is what a
    verifier can actually hash. They differ whenever a rebuild ran.
    """
    prov = STATE.with_name("wow_kb_provenance.json")
    prov.parent.mkdir(parents=True, exist_ok=True)
    prov.write_text(json.dumps({
        "url": URL, "upstream": "https://github.com/gBlaku/wow-forever-kb",
        "build": build, "sha256": digest,
        "source_sha256": sha256(TARGET) if TARGET.is_file() else "",
        "checked_at": stamp(),
        "counts": counts,
    }, indent=2), newline="")
    return prov


def _refresh(force=False):
    try:
        current = markers()
        previous = json.loads(STATE.read_text()) if STATE.exists() else {}
    except Exception as exc:
        print(f"WOW KB REFRESH FAILED: cannot read upstream markers: {exc}")
        return 1

    if not force and previous.get("last_modified") == current["last_modified"] \
            and previous.get("etag") == current["etag"] and TARGET.exists():
        return 0  # silent, no model spend, no Telegram message

    tmp = TARGET.with_suffix(".db.tmp")
    try:
        urllib.request.urlretrieve(URL, tmp)
        build, counts = validate(tmp)
        digest = sha256(tmp)
        if TARGET.exists() and TARGET.read_bytes() == tmp.read_bytes():
            # The source agrees with what we hold: the stamp still moves, because
            # "checked just now" and "not looked at" are different facts.
            write_provenance(build, digest, counts)
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({**current, "build": build, "sha256": digest,
                                         "checked_at": stamp()}, indent=2), newline="")
            return 0
        if TARGET.exists():
            TARGET.replace(PREV)
        tmp.replace(TARGET)

        # The upstream DB has no recipes table. Rebuild it from the client DB2
        # export on every swap so the local copy stays a complete index.
        result = subprocess.run([sys.executable, str(RECIPE_INDEX),
                                 "--db", str(TARGET)],
                                capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            raise RuntimeError(f"recipe index build failed: "
                               f"{(result.stderr or result.stdout).strip()[-400:]}")
        counts["recipes"] = int(json.loads(result.stdout)["recipes"])
        counts["recipe_reagents"] = int(json.loads(result.stdout)["recipe_reagents"])
        ref = subprocess.run([sys.executable, str(REFERENCE_INDEX),
                              "--db", str(TARGET)],
                             capture_output=True, text=True, timeout=300)
        if ref.returncode != 0:
            raise RuntimeError(f"reference index build failed: "
                               f"{(ref.stderr or ref.stdout).strip()[-400:]}")
        counts.update(json.loads(ref.stdout)["counts"])
        build, _ = validate(TARGET)

        notes = []
        for cmd in ("xcheck", "audit"):
            r = subprocess.run([sys.executable, str(RECIPE_TOOL), cmd],
                               capture_output=True, text=True, timeout=120)
            tail = (r.stdout or r.stderr).strip().splitlines()
            notes.append(f"{cmd}: rc={r.returncode} " + (tail[-1] if tail else "no output"))

        prov = write_provenance(build, digest, counts)
        notes.append(f"provenance: {prov}")

        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({**current, "build": build, "sha256": digest,
                                     "checked_at": stamp()}, indent=2), newline="")
        summary = (f"WOW KB UPDATED: build {build} | sha256 {digest[:12]} | "
                   f"items {counts['items']}, quests {counts['quests']}, "
                   f"npcs {counts['npcs']}, sources {counts['item_sources']}, "
                   f"recipes {counts.get('recipes', 0)}, "
                   f"spells {counts.get('db2_spells', 0)}, "
                   f"reference tables {sum(1 for k in counts if k.startswith('db2_'))} | "
                   + " | ".join(notes))
        log(summary)
        print(summary)
        return 0
    except Exception as exc:
        msg = f"WOW KB REFRESH FAILED: {type(exc).__name__}: {exc}"
        log(msg)
        print(msg)
        return 1
    finally:
        if tmp.exists():
            tmp.unlink()


def main():
    """One tick: refresh the KB, then let the build watcher react to it.

    `--force` is the healing table's entry point: it skips the unchanged-markers
    short circuit so a stale stamp is re-checked and re-stamped. The watcher
    rides the same tick either way — its lines are printed after the refresh
    summary (or alone, when the KB did not move) — and a watcher failure never
    turns the refresh red.
    """
    code = _refresh(force="--force" in sys.argv[1:])
    for line in client_build_lines():
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())