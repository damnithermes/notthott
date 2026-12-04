#!/usr/bin/env python3
"""verify.py — prove a repair worked, and leave a receipt that says what it saw.

`wow-learning/repairs.json` names one action and one verify per machine signal.
This script is the verify half: it is run twice per attempt, once before the
action and once after, and it prints one JSON receipt either way. The runner
(`heal.py`) compares the phases:

  * the before receipt must find the signal present, or the verify cannot see
    what it claims to check and the repair is refused as blind;
  * the after receipt must find it gone, with every check green.

A receipt is the difference between "verified" and "the command exited 0". It
names each check, what it observed, and (when a page was read) the digest of the
bytes it read. An implementation that prints nothing, prints prose, or omits
`signal_present` is `verify_never_ran`, not a pass.

  --kind read_model_id    the id is in the read model, and its page renders
  --kind stamp_fresher    a sync job's stamp moved forward and the served file
                          is the one the stamp names (`source_sha256`, or the
                          upstream `sha256` when the job records only that)
  --kind route_bytes      the route answers with image bytes, not a 404 page
  --kind recipe_verified  `recipe_tool.py show` reports VERIFIED for the item

Exit codes: 0 a receipt was produced (read `signal_present`), 3 a dependency is
absent so nothing could be checked (never a pass), 2 usage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

SCHEMA = "notthott-repair-receipt/1"
ROOT = Path(os.environ.get("NOTTHOTT_HOME")
            or Path(__file__).resolve().parents[1])
READ_DB = ROOT / "wow-sync/databases/recipes/wow-forever-db/wow_read.db"
RECIPES_DB = ROOT / "wow-sync/databases/recipes/wow-forever-db/verified_recipes.db"
RECIPE_TOOL = ROOT / "wow-sync/databases/recipes/recipe-db/recipe_tool.py"
TIMEOUT = 15
MAX_HTML = 2 * 1024 * 1024
MAX_IMAGE = 1024 * 1024
USER_AGENT = "notthott-repair-verify/1 (+https://github.com/damnithermes/notthott)"
MAGIC = {"png": b"\x89PNG\r\n\x1a\n", "jpeg": b"\xff\xd8\xff"}


def check(name, ok, observed):
    return {"name": name, "ok": bool(ok), "observed": str(observed)}


def fetch(url, cap):
    """One GET. Returns (status, content_type, body) or raises a named refusal."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read(cap + 1)
            return response.status, response.headers.get("Content-Type", ""), body
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), b""
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RuntimeError(f"cannot fetch {url}: {exc}") from None


def read_model_id(args):
    read_db = Path(args.read_db or READ_DB)
    if not read_db.is_file():
        return None, f"no read model at {read_db}"
    table = {"item": "r_items", "quest": "r_quests", "npc": "r_npcs"}.get(args.space)
    if table is None:
        return None, f"unknown id space {args.space!r}"
    import sqlite3
    con = sqlite3.connect(f"file:{read_db}?mode=ro", uri=True)
    try:
        row = con.execute(f"SELECT name FROM {table} WHERE id = ?",
                          (int(args.id),)).fetchone()
    finally:
        con.close()
    checks = [check("read_model", row is not None,
                    f"{table} {'has' if row else 'lacks'} id {args.id}"
                    + (f" ({row[0]})" if row else ""))]
    fetched = None
    if args.url:
        status, content_type, body = fetch(args.url, MAX_HTML)
        rendered = status == 200 and "text/html" in content_type and bool(body.strip())
        checks.append(check("page_renders", rendered,
                            f"HTTP {status} {content_type or 'no content-type'}, "
                            f"{len(body)} bytes"))
        fetched = {"url": args.url, "status": status,
                   "content_type": content_type,
                   "body_sha256": "sha256:" + hashlib.sha256(body).hexdigest(),
                   "bytes": len(body)}
    return checks, None, fetched


def stamp_fresher(args):
    state = Path(args.state)
    source = Path(args.source)
    if not state.is_file():
        return None, f"no provenance at {state}"
    if not source.is_file():
        return None, f"no source file at {source}"
    try:
        provenance = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"cannot read {state}: {exc}"
    since = str(args.since or "")
    stamp = str(provenance.get("checked_at") or "")
    fresh = bool(stamp) and stamp > since
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    # The served file is rebuilt from the upstream download, so a job that
    # records both digests must be judged on the served one; the upstream
    # digest is the fallback for a provenance written before that distinction.
    expected = str(provenance.get("source_sha256") or provenance.get("sha256") or "")
    agrees = expected == digest
    checks = [check("stamp", fresh, f"checked_at {stamp or 'missing'} "
                                    f"{'>' if fresh else '<='} {since or 'missing'}"),
              check("source_agrees", agrees,
                    f"provenance {'source_sha256' if provenance.get('source_sha256') else 'sha256'} "
                    f"{expected[:12]} {'==' if agrees else '!='} {digest[:12]}")]
    return checks, None, None


def route_bytes(args):
    status, content_type, body = fetch(args.url, MAX_IMAGE)
    magic = MAGIC.get(args.magic)
    checks = [check("route_status", status == 200, f"HTTP {status}"),
              check("content_type", "image/" in content_type,
                    content_type or "no content-type"),
              check("body_bytes", len(body) >= args.min_bytes,
                    f"{len(body)} bytes (min {args.min_bytes})")]
    if magic is not None:
        checks.append(check("magic", body.startswith(magic),
                            f"{'starts with' if body.startswith(magic) else 'not'} "
                            f"{args.magic}"))
    fetched = {"url": args.url, "status": status, "content_type": content_type,
               "body_sha256": "sha256:" + hashlib.sha256(body).hexdigest(),
               "bytes": len(body)}
    return checks, None, fetched


def recipe_verified(args):
    tool = Path(args.recipe_tool or RECIPE_TOOL)
    db = Path(args.recipes_db or RECIPES_DB)
    if not tool.is_file():
        return None, f"no recipe_tool.py at {tool}"
    if not db.is_file():
        return None, f"no recipes database at {db}"
    import sqlite3
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute(
            "SELECT name, status FROM recipes WHERE output_id = ?",
            (int(args.id),)).fetchone()
    except sqlite3.Error as exc:
        con.close()
        return None, f"cannot read {db}: {exc}"
    con.close()
    if row is None:
        return [check("recipe_row", False,
                      f"no recipe produces item {args.id}")], None, None
    proc = subprocess.run([sys.executable, str(tool), "show", row[0]],
                          capture_output=True, text=True, timeout=60, cwd=str(tool.parent))
    first = (proc.stdout or proc.stderr).strip().splitlines()
    line = first[0] if first else ""
    verified = proc.returncode == 0 and line.endswith("[VERIFIED]")
    checks = [check("recipe_row", True, f"{row[0]} (stored status {row[1]})"),
              check("recipe_tool_show", verified,
                    f"rc={proc.returncode} {line[:80]!r}")]
    return checks, None, None


KINDS = {"read_model_id": read_model_id, "stamp_fresher": stamp_fresher,
         "route_bytes": route_bytes, "recipe_verified": recipe_verified}


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--kind", required=True, choices=sorted(KINDS))
    parser.add_argument("--phase", required=True, choices=("before", "after"))
    parser.add_argument("--id")
    parser.add_argument("--space", default="item")
    parser.add_argument("--url")
    parser.add_argument("--read-db")
    parser.add_argument("--state")
    parser.add_argument("--source")
    parser.add_argument("--since")
    parser.add_argument("--min-bytes", type=int, default=64)
    parser.add_argument("--magic", choices=sorted(MAGIC))
    parser.add_argument("--recipe-tool")
    parser.add_argument("--recipes-db")
    args = parser.parse_args(argv)

    try:
        result = KINDS[args.kind](args)
    except RuntimeError as exc:
        print(f"verify refused: {exc}")
        return 3
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"verify refused: {exc}")
        return 3

    if len(result) == 2:            # a dependency is missing: never a pass
        print(f"verify refused: {result[1]}")
        return 3
    checks, _refusal, fetched = result
    receipt = {"schema": SCHEMA, "kind": args.kind, "phase": args.phase,
               "signal_present": not all(row["ok"] for row in checks),
               "checks": checks}
    if fetched:
        receipt["fetched"] = fetched
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
