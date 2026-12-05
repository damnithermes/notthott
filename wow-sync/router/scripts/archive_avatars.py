#!/usr/bin/env python3
"""archive_avatars.py — render the cast's looks into the site's avatar cache.

The cast is data (`wow-site/data/comments/cast.json`). Each member carries a
resolved `look` — race, gender, model, every customisation choice by id, and one
item per armour slot — produced by `avatars/looks.py` and embedded by
`make_cast.py`. This script is the driver: it reads that record, asks
`avatar_look.py` for a geometry+pixel job, and hands the jobs to
`render_bust.js` in one node process.

It makes no appearance decision. There is no seed, no choice pool and no item
picker here; a member with `"look": null` is reported and skipped, not given a
default. That is the whole split: `looks.py` decides, this file draws.

    cast.json (each member's `look`)
        -> avatar_look.resolve()   -> one job per size
        -> render_batch.js         -> <id>.png and <id>@2x.png

Nothing Blizzard-derived is written inside the tree: extracted models and pages
land in `$XDG_CACHE_HOME/notthott/avatars`, and the renders land in the site's
gitignored cache, `wow-sync/databases/comment-avatars/` by default. Both stay
display-only and are never committed, goldened or vendored.

Usage:
    archive_avatars.py --plan
    archive_avatars.py --limit 3 --sizes 44 88
    archive_avatars.py --only marlow,tusk --force

The client paths come from the environment so a checkout can point at whatever
install it owns:

    FORGE      path to the `forge` binary
    DEFS       path to the wowdbdefs directory
    LISTFILE   community listfile csv
    WOW_CLIENT the World of Warcraft install
    CACHE      defaults to ${XDG_CACHE_HOME:-~/.cache}/notthott/avatars
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "avatars"))

import avatar_armour  # noqa: E402  (same tree, imported after the path is set)
import avatar_look  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
CACHE = Path(os.environ.get("CACHE")
             or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
             / "notthott" / "avatars")
# The cache `wow-site/avatars.py` reads. NOTTHOTT_AVATARS overrides the reader,
# not this writer, so a gate can point the site at a throwaway directory.
RENDERS = ROOT / "wow-sync" / "databases" / "comment-avatars"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cast", type=Path, default=ROOT / "wow-site/data/comments/cast.json")
    ap.add_argument("--tables", type=Path, default=CACHE / "tables")
    ap.add_argument("--raw", type=Path, default=CACHE / "raw")
    ap.add_argument("--renders", type=Path, default=RENDERS)
    ap.add_argument("--sizes", type=int, nargs="+", default=[44, 88],
                    help="display size first, then its retina multiples")
    ap.add_argument("--only", default="", help="comma-separated cast ids")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true", help="re-render even when cached")
    ap.add_argument("--plan", action="store_true", help="report what would render, draw nothing")
    args = ap.parse_args(argv)

    forge = Path(os.environ.get("FORGE", "forge"))
    defs = os.environ.get("DEFS")
    listfile = Path(os.environ.get("LISTFILE", ""))
    client = Path(os.environ.get("WOW_CLIENT", "wow-client"))

    try:
        document = json.loads(args.cast.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.cast}: {exc}", file=sys.stderr)
        return 2
    members = [m for m in document.get("members") or [] if isinstance(m, dict)]
    # `--only` and `--limit` narrow what is rendered, never what the file means:
    # every run reports the whole cast's refusals, not just the subset's.
    refused = [m.get("id") for m in members if not m.get("look")]
    whole = len(members)
    if args.only:
        wanted = {one.strip() for one in args.only.split(",") if one.strip()}
        members = [m for m in members if m.get("id") in wanted]
    if args.limit:
        members = members[: args.limit]
    if args.plan:
        print(json.dumps({"cast": whole, "selected": len(members),
                          "sizes": args.sizes, "no_look": refused,
                          "renders": str(args.renders)}))
        return 0
    if not forge.is_file():
        print(f"no forge at {forge}", file=sys.stderr)
        return 3
    if not listfile.is_file():
        print(f"no listfile at {listfile}", file=sys.stderr)
        return 3

    try:
        tables = avatar_look.Tables(args.tables)
        reader = avatar_look.Client(forge, client, defs, listfile, args.raw)
    except avatar_look.LookError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    args.renders.mkdir(parents=True, exist_ok=True)
    items = avatar_armour.ItemTables(args.tables, tables.texture_files)
    jobs, skipped = avatar_look.resolve_all(reader, tables, members, args.renders,
                                            args.sizes, items)
    if not args.force:
        missing = [job for job in jobs if not Path(job["out"]).is_file()]
        skipped = skipped + [{"id": f"cached:{Path(job['out']).name}",
                              "error": "render already present"}
                             for job in jobs if Path(job["out"]).is_file()]
        jobs = missing
    # A slot whose component pages this install does not hold draws nothing.
    # That is honest only if the run says so: a silent set of bare busts reads
    # as "the look had no armour", which is a different fact.
    no_armour = {}
    for job in jobs:
        for slot in job.get("armour_skipped") or []:
            no_armour.setdefault(job.get("id"), set()).add(slot)
    no_armour = {cid: sorted(slots) for cid, slots in no_armour.items()}
    if not jobs:
        print(json.dumps({"ok": True, "rendered": 0, "failed": skipped,
                          "cast": whole, "selected": len(members),
                          "armour_skipped": no_armour}))
        return 0

    try:
        summary = avatar_look.render(jobs)
    except avatar_look.LookError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    failed = list(summary.get("failed") or []) + skipped
    print(json.dumps({"ok": not failed, "rendered": summary.get("rendered", 0),
                      "failed": failed, "cast": whole, "selected": len(members),
                      "armour_skipped": no_armour}))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
