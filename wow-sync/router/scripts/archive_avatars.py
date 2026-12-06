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

**A look that names armour this install cannot draw is refused, not drawn.**
The runner-up answer — a bust of a plate-wearing warrior in bare skin — does not
read as "texture missing"; it reads as a design the tables never named, which is
the one thing `wow-site/avatars.py`'s docstring forbids. So:

* a member whose look names a slot that did not fully resolve writes **no PNG**,
  is listed under `refused` with the display id and the texture pages that
  failed, and any PNG an earlier run left under that id is removed from the
  cache. The site then draws its class-coloured disc, because `has()` answers
  false for a missing file;
* a look that genuinely names no armour (a bare-chested design) is untouched by
  this rule: there is nothing to fail;
* the run writes a report — `wow-sync/router/data/comment-avatars.json`, one
  line per cast member, committed so a wrong bake is visible in a diff instead
  of only on the site — and then runs `--verify` over it as its last step.
  `--verify` re-reads every written render's record against the cast and the
  cache, and fails on: a PNG written for a member whose armour did not resolve,
  a PNG on disk with no report line, a report line whose PNG is gone, and a
  member this run selected that has no report line at all.

Usage:
    archive_avatars.py --plan
    archive_avatars.py --limit 3 --sizes 44 88
    archive_avatars.py --only marlow,tusk --force
    archive_avatars.py --verify            # re-read the report, draw nothing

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
# The run's record. Committed; the renders beside it are not.
REPORT = ROOT / "wow-sync" / "router" / "data" / "comment-avatars.json"


def _relative(path) -> str:
    """A path as the repository spells it, or the bare name when it is outside."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return Path(path).name


def remove(renders: Path, member_id: str, sizes: list) -> list:
    """Take one member's renders out of the cache; return the names removed."""
    out = []
    for name in avatar_look.names_for(member_id, sizes):
        try:
            (renders / name).unlink()
            out.append(name)
        except FileNotFoundError:
            continue
    return out


def verify(document: dict, cast: dict, renders: Path) -> list:
    """Every way a report can disagree with the cast and the cache.

    The rules, in the order the card names them:

    * a render written for a member whose look names an armour slot the report
      does not show as drawn is the shipped bug — one finding, naming the
      member, the slot and the file;
    * a PNG in the cache with no report line, or whose line is not a render, is
      a file the site would serve on a claim nobody made;
    * a line that says a file was written and the file is gone is the other half
      of the same lie;
    * a member this run selected with no line at all was silently skipped.

    A line for a member the cast no longer names is a stale report and a finding
    too: the point of committing the report is that it describes the cast it was
    baked against.
    """
    sizes = [int(size) for size in document.get("sizes") or [44, 88]]
    members = {member.get("id"): member
               for member in cast.get("members") or [] if isinstance(member, dict)}
    selected = list(document.get("selected") or [])
    lines, problems = {}, []
    for line in document.get("members") or []:
        if not isinstance(line, dict):
            problems.append(f"a report line is not an object: {line!r}")
            continue
        member_id = line.get("id")
        if member_id in lines:
            problems.append(f"{member_id}: two report lines for one member")
        lines[member_id] = line
    for member_id in members:
        if member_id not in lines:
            problems.append(f"{member_id}: in the cast, with no report line")
    for member_id in selected:
        if member_id not in lines:
            problems.append(f"{member_id}: selected by this run, with no report line")
    drawn = ("rendered", "cached")
    for member_id, line in lines.items():
        state = line.get("state")
        member = members.get(member_id) or {}
        look = member.get("look") or {}
        if member_id in selected and state == "not-selected":
            problems.append(f"{member_id}: selected by this run and reported as not selected")
        if member_id not in selected and state != "not-selected":
            problems.append(f"{member_id}: reported as {state!r} and not selected by this run")
        if state in drawn:
            if not look:
                problems.append(f"{member_id}: a render was written for a member "
                                "whose look is null")
            named = sorted((look.get("armour") or {}))
            painted = sorted(line.get("armour") or {})
            if named != painted:
                problems.append(
                    f"{member_id}: a PNG was written for a member whose armour did not "
                    f"resolve: the look names {named or 'no slots'}, the render drew "
                    f"{painted or 'none'}")
            if state == "rendered" and "drawn" not in line:
                problems.append(f"{member_id}: a render was written and its line does "
                                "not say which geosets it drew")
            for name in line.get("files") or []:
                target = renders / name
                if not target.is_file() or target.stat().st_size == 0:
                    problems.append(f"{member_id}: the report says {name} was written "
                                    "and it is not there")
        elif state in ("refused", "failed", "skipped", "no-look"):
            for name in avatar_look.names_for(member_id, sizes):
                if (renders / name).is_file():
                    problems.append(f"{member_id}: reported {state}, and {name} is still "
                                    "in the cache and would be served")
        elif state != "not-selected":
            problems.append(f"{member_id}: unknown state {state!r}")
    for png in sorted(renders.glob("*.png")):
        member_id = png.stem.split("@")[0]
        if member_id not in lines:
            problems.append(f"{png.name}: in the cache with no report line")
    return problems


def write_report(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def verify_run(args) -> int:
    """`--verify`: the report and the cache, re-read. Draws nothing."""
    try:
        document = json.loads(args.report.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"no report at {args.report}: nothing has been baked, or it was deleted",
              file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.report}: {exc}", file=sys.stderr)
        return 2
    try:
        cast = json.loads(args.cast.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.cast}: {exc}", file=sys.stderr)
        return 2
    problems = verify(document, cast, args.renders)
    for problem in problems:
        print(f"FAIL verify: {problem}")
    if problems:
        return 1
    print(f"PASS — {_relative(args.report)} agrees with the cast and "
          f"{_relative(args.renders)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cast", type=Path, default=ROOT / "wow-site/data/comments/cast.json")
    ap.add_argument("--tables", type=Path, default=CACHE / "tables")
    ap.add_argument("--raw", type=Path, default=CACHE / "raw")
    ap.add_argument("--renders", type=Path, default=RENDERS)
    ap.add_argument("--report", type=Path, default=REPORT,
                    help="the run's record, committed; the renders are not")
    ap.add_argument("--sizes", type=int, nargs="+", default=[44, 88],
                    help="display size first, then its retina multiples")
    ap.add_argument("--only", default="", help="comma-separated cast ids")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true", help="re-render even when cached")
    ap.add_argument("--plan", action="store_true", help="report what would render, draw nothing")
    ap.add_argument("--verify", action="store_true",
                    help="re-read the report and the cache, draw nothing")
    args = ap.parse_args(argv)

    if args.verify:
        return verify_run(args)

    forge = Path(os.environ.get("FORGE", "forge"))
    defs = os.environ.get("DEFS")
    listfile = Path(os.environ.get("LISTFILE", ""))
    client = Path(os.environ.get("WOW_CLIENT", "wow-client"))

    try:
        document = json.loads(args.cast.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.cast}: {exc}", file=sys.stderr)
        return 2
    members = [m for m in document.get("members") or []
               if isinstance(m, dict) and m.get("id")]
    # `--only` and `--limit` narrow what is rendered, never what the file means:
    # every run reports the whole cast, and the members it did not look at say
    # so instead of vanishing from the report.
    whole = len(members)
    chosen = members
    if args.only:
        wanted = {one.strip() for one in args.only.split(",") if one.strip()}
        chosen = [m for m in members if m.get("id") in wanted]
    if args.limit:
        chosen = chosen[: args.limit]
    selected = [m.get("id") for m in chosen]
    no_look = [m.get("id") for m in members if not m.get("look")]
    if args.plan:
        print(json.dumps({"cast": whole, "selected": len(chosen),
                          "sizes": args.sizes, "no_look": no_look,
                          "renders": str(args.renders), "report": str(args.report)}))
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
    jobs, refused, skipped = avatar_look.resolve_all(reader, tables, chosen,
                                                     args.renders, args.sizes, items)

    # One line per member, in cast order. Anything this run did not look at is
    # named as such rather than left out: a report that silently covers part of
    # the cast is the same defect as a bake that silently skips a member.
    lines = {}
    for member in members:
        member_id = member["id"]
        if member_id not in selected:
            lines[member_id] = {"id": member_id, "state": "not-selected",
                                "why": "this run narrowed the cast"}
        elif not member.get("look"):
            lines[member_id] = {"id": member_id, "state": "no-look",
                                "why": member.get("look_reason")
                                or "the tables could not resolve a look for this member"}
    for entry in refused:
        lines[entry["id"]] = {"id": entry["id"], "state": "refused",
                              "why": entry["why"],
                              "armour_missing": entry["armour_missing"]}
    for entry in skipped:
        lines[entry["id"]] = {"id": entry["id"], "state": "skipped", "why": entry["why"]}

    # A refused or failed member must not keep serving a PNG from an earlier
    # run: `avatars.has()` answers true for any file, so leaving one behind is
    # the same lie with an older timestamp. A member with no line yet is the
    # one that will render (its line lands in `by_member` below) — it has no
    # refusal to clean up, so it must not be indexed here.
    removed = []
    for member_id in selected:
        if lines.get(member_id, {}).get("state") in ("refused", "skipped", "no-look"):
            gone = remove(args.renders, member_id, args.sizes)
            if gone:
                removed.extend(gone)
                lines[member_id]["removed"] = gone

    by_member = {}
    for job in jobs:
        by_member.setdefault(job["id"], []).append(job)
    cached = []
    if not args.force:
        cached = [job for job in jobs if Path(job["out"]).is_file()]
        jobs = [job for job in jobs if not Path(job["out"]).is_file()]

    summary = avatar_look.render(jobs) if jobs else {"rendered": 0, "failed": []}
    failures = {Path(item["out"]).name: item.get("error") or "the renderer failed"
                for item in summary.get("failed") or []}
    cached_names = {Path(job["out"]).name for job in cached}
    # The set each render actually drew, from the renderer's own report. Without
    # it "the render is missing a chunk" is an opinion; with it, it is a diff
    # between two sets of integers, and `testing/avatar_geoset.py --scan` can
    # name the member whose set contradicts the mesh.
    drawn = {Path(out).name: ids for out, ids in (summary.get("drawn") or {}).items()}
    for member_id, member_jobs in by_member.items():
        names = avatar_look.names_for(member_id, args.sizes)
        if any(name in failures for name in names):
            why = next(failures[name] for name in names if name in failures)[:600]
            lines[member_id] = {"id": member_id, "state": "failed", "why": why}
            gone = remove(args.renders, member_id, args.sizes)
            if gone:
                removed.extend(gone)
                lines[member_id]["removed"] = gone
            continue
        line = {
            "id": member_id,
            "state": "cached" if all(name in cached_names for name in names) else "rendered",
            "files": names,
            "armour": member_jobs[0].get("armour") or {},
        }
        if names[0] in drawn:
            line["drawn"] = drawn[names[0]]
        lines[member_id] = line

    report = {"cast": _relative(args.cast), "sizes": args.sizes,
              "selected": selected,
              "members": [lines[m["id"]] for m in members]}
    write_report(args.report, report)

    # The last step of every bake: the record it just wrote, re-read the way a
    # reader and the next run would. A bake that cannot pass its own record is
    # red, and it cannot leave the current 200 undressed PNGs behind again.
    problems = verify(report, document, args.renders)
    for problem in problems:
        print(f"FAIL verify: {problem}")
    failed = bool(problems) or bool(skipped) or bool(failures)
    print(json.dumps({"ok": not failed, "rendered": summary.get("rendered", 0),
                      "cached": sorted(cached_names), "failed": failures,
                      "refused": {entry["id"]: entry["why"] for entry in refused},
                      "skipped": {entry["id"]: entry["why"] for entry in skipped},
                      "removed": sorted(removed),
                      "cast": whole, "selected": len(chosen),
                      "report": str(args.report)}))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
