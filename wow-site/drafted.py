"""drafted.py — serve the guide `char_guide.py` drafted, read-only.

`wow-leveling/router/scripts/char_guide.py` is the one leveling entry point the
site does not run. It shells out to `node tools/polestar.js` against the
vendored polestar checkout and it writes `wow-leveling/out/<slug>/` — the
guides, `pack.json`, `evidence.json` and `plan.md`. A request path that writes
is outside this module's contract, and a host without Node cannot run the
drafter at all.

So the shape is draft-ahead: an operator runs the documented CLI as a batch job

    python3 wow-leveling/router/scripts/char_guide.py --char <slug>

and this module reads the folder it left behind. It starts nothing, imports
nothing from the neighbour, and opens every file read-only with a bound. A
missing folder is a named refusal that says which host dependency is missing,
so a visitor is never told "no guide" when the real cause is a host with no
Node, or a checkout with no polestar.

Nothing here reads `plan.md`: it repeats the numbers in `evidence.json` and
carries absolute host paths, and a visitor's page must not leak the operator's
filesystem. The guide bodies and the evidence are the whole document.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import search

# Where `char_guide.py --out` defaults to, repo-relative. `NOTTHOTT_HOME`
# relocates it with the rest of the tree, exactly as the tools resolve it.
FOLDER = "wow-leveling/out"
# The vendored checkout the drafter shells into; gitignored, so it may be absent.
POLESTAR = "wow-leveling/router/polestar/polestar"
DRAFT_COMMAND = "python3 wow-leveling/router/scripts/char_guide.py --char {slug}"

MAX_EVIDENCE_BYTES = 1_000_000
MAX_GUIDE_BYTES = 64_000
MAX_GUIDES = 32
MAX_GUIDE_LINES = 2_000
DETAIL_LIMIT = 600

SITE = {
    "character_invalid": "A character is a lowercase first-last slug.",
    "guide_not_drafted":
        "No drafted guide exists for this character on this host. A guide is "
        "drafted ahead of time as a batch job, and this page serves the folder "
        "that job leaves behind.",
    "node_missing":
        "This host has no Node runtime, which the leveling drafter needs, so "
        "no guide can be drafted here.",
    "polestar_missing":
        "This host has no vendored polestar checkout, which the leveling "
        "drafter runs against, so no guide can be drafted here.",
    "guide_unreadable":
        "The drafted folder exists but its evidence or guides cannot be read "
        "as the drafter's output, so this page will not present it.",
    "guide_failed":
        "The drafted folder records a failed draft, so it is not served as a "
        "guide.",
}

# Codes whose detail names this host's files, folders or binaries: the
# sentence above is the visitor's, and the drafter's diagnostic stays in the
# process log. Only the request refusals above keep a detail.
HOST_CODES = frozenset({"guide_not_drafted", "node_missing", "polestar_missing",
                        "guide_unreadable", "guide_failed"})


class Refusal(Exception):
    """A named refusal: a code from `SITE` (or the request layer) plus detail."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = clip(detail)

    def block(self):
        """The page's refusal: a sentence, and only a visitor's detail."""
        return {"code": self.code, "text": SITE.get(self.code, REFUSED_TEXT),
                "detail": "" if self.code in HOST_CODES else self.detail}


REFUSED_TEXT = "The drafted guide cannot be served by name."

# An absolute path prefix, as the drafter writes it into playtest lines and the
# evidence's `guide_files`. A visitor's page names the guide, never the host.
ABS_PREFIX = re.compile(r"(?<![\w:/])/(?:[^\s/:]+/)+")


def without_paths(text):
    """Drop absolute directory prefixes; keep the file name and line number."""
    return ABS_PREFIX.sub("", str(text))


def clip(detail):
    """One line, no host path, bounded — a refusal detail is page text."""
    text = " ".join(str(detail or "").split())
    root = str(search.module_root())
    text = text.replace(root + "/", "").replace(root, "<root>")
    return without_paths(text)[:DETAIL_LIMIT]


def folder(slug):
    return search.module_root() / FOLDER / slug


# ---------------------------------------------------------------- refusals

def missing_dependency(slug):
    """Why no drafted folder exists: the host gate first, then the batch job.

    Node and the checkout are checked before `guide_not_drafted` so that a
    host which *cannot* draft says so, instead of implying the operator simply
    has not run the job yet.
    """
    if shutil.which("node") is None:
        return Refusal("node_missing", "no node on PATH")
    if not (search.module_root() / POLESTAR).is_dir():
        return Refusal("polestar_missing", f"no checkout at {POLESTAR}")
    return Refusal("guide_not_drafted",
                   f"no drafted folder at {FOLDER}/{slug}; run "
                   + DRAFT_COMMAND.format(slug=slug))


# ---------------------------------------------------------------- reading

def _read_json(path, what):
    try:
        if not path.is_file() or path.stat().st_size > MAX_EVIDENCE_BYTES:
            raise Refusal("guide_unreadable", f"{what} is missing or over "
                                              f"{MAX_EVIDENCE_BYTES:,} bytes")
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Refusal:
        raise
    except (OSError, ValueError) as exc:
        raise Refusal("guide_unreadable", f"{what}: {exc}")
    if not isinstance(data, dict):
        raise Refusal("guide_unreadable", f"{what} is not a JSON object")
    return data


def _read_guide(path):
    """One guide file as lines, bounded in bytes and lines; never a whole file."""
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_GUIDE_BYTES + 1)
    except OSError as exc:
        raise Refusal("guide_unreadable", f"{path.name}: {exc}")
    truncated = len(raw) > MAX_GUIDE_BYTES
    text = raw[:MAX_GUIDE_BYTES].decode("utf-8", "replace")
    lines = text.splitlines()
    if len(lines) > MAX_GUIDE_LINES:
        lines = lines[:MAX_GUIDE_LINES]
        truncated = True
    return [without_paths(line) for line in lines], truncated


def _draft_records(evidence):
    """The drafter's per-guide records, keyed by guide id; counts only."""
    draft = evidence.get("draft") if isinstance(evidence.get("draft"), dict) else {}
    records = {}
    for row in draft.get("guides") or []:
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            records[row["id"]] = row
    return records


def _guides(path, evidence):
    guides_dir = path / "guides"
    if not guides_dir.is_dir():
        raise Refusal("guide_unreadable", "no guides/ directory in the folder")
    files = sorted(guides_dir.glob("*.guide"), key=lambda item: item.name)
    if not files:
        raise Refusal("guide_unreadable", "guides/ holds no .guide file")
    if len(files) > MAX_GUIDES:
        raise Refusal("guide_unreadable",
                      f"guides/ holds {len(files)} files, over the {MAX_GUIDES} "
                      "this page reads")
    records = _draft_records(evidence)
    rows = []
    for file in files:
        lines, truncated = _read_guide(file)
        header = _header(lines)
        guide_id = header.get("guide") or file.stem
        record = records.get(guide_id) or {}
        rows.append({
            "file": f"guides/{file.name}",
            "id": guide_id,
            "title": header.get("title") or file.stem,
            "zone": header.get("zone"),
            "levels": header.get("levels"),
            "next": header.get("next") or None,
            "quests": record.get("quests"),
            "steps": record.get("steps"),
            "lines": lines,
            "truncated": truncated,
        })
    return rows


def _header(lines):
    """The `key value` header lines a .guide starts with, as a mapping."""
    header = {}
    for line in lines:
        if not line or line.startswith("#") or line[0].isspace():
            continue
        key, _, value = line.partition(" ")
        if key in ("step", "goto", "fly", "complete", "accept", "turnin"):
            break
        header[key] = value.strip()
    return header


def _hand(raw):
    """The hand sweep, bounded: held quests whose follow-on is outside the route."""
    if not isinstance(raw, dict):
        return None
    rows = []
    for row in (raw.get("outside_route") or [])[:40]:
        if not isinstance(row, dict):
            continue
        hops = row.get("next") if isinstance(row.get("next"), list) else []
        hop = hops[0] if hops and isinstance(hops[0], dict) else {}
        rows.append({
            "id": row.get("id"),
            "name": clip(str(row.get("name") or "")),
            "level": row.get("level"),
            "complete": bool(row.get("complete")),
            "next": {
                "id": hop.get("id"),
                "name": clip(str(hop.get("name") or "")),
                "xp": hop.get("xp"),
                "zone": hop.get("zone"),
            },
        })
    return {"held": raw.get("held"), "complete": raw.get("complete"),
            "not_routed": raw.get("not_routed"), "rows": rows}


def _summary(evidence):
    draft = evidence.get("draft") if isinstance(evidence.get("draft"), dict) else {}
    playtest = evidence.get("playtest") if isinstance(evidence.get("playtest"), dict) else {}
    gate = evidence.get("gate") if isinstance(evidence.get("gate"), dict) else {}
    source = evidence.get("source") if isinstance(evidence.get("source"), dict) else {}
    warnings = [clip(item)[:400] for item in (evidence.get("warnings") or [])
                if isinstance(item, str)]
    return {
        "generated": evidence.get("generated"),
        "level": evidence.get("level"),
        "race": evidence.get("race"),
        "class": evidence.get("class"),
        "faction": evidence.get("faction"),
        "captured": source.get("captured"),
        "lastsynced": source.get("lastsynced"),
        "age_days": source.get("age_days"),
        "age_source": source.get("age_source"),
        "quests_source": source.get("quests_source"),
        "completed": gate.get("completed"),
        "known": gate.get("known"),
        "unknown": len(gate.get("unknown") or []),
        "steps": draft.get("steps"),
        "distinct_quests": draft.get("distinct_quests"),
        "guide_sha256": evidence.get("guide_sha256"),
        "playtest": {
            "ok": playtest.get("ok"),
            "guides": playtest.get("guides"),
            "fails": playtest.get("fails"),
            "seconds": playtest.get("seconds"),
            "lines": [clip(item)[:400] for item in (playtest.get("lines") or [])
                      if isinstance(item, str)][:20],
        },
        "warnings": warnings[:20],
        "hand": _hand(evidence.get("hand")),
    }


# ---------------------------------------------------------------- documents

def _draft_failed(evidence):
    """The drafter's own exit-4 reasons, if it recorded one."""
    error = evidence.get("error")
    if not error:
        return None
    return Refusal("guide_failed", str(error))


def guide(slug):
    """`drafted-guide`: the folder's evidence and guide bodies, or a refusal."""
    path = folder(slug)
    if not path.is_dir():
        refusal = missing_dependency(slug)
        return refusal_document(slug, refusal)
    try:
        evidence = _read_json(path / "evidence.json", "evidence.json")
        failed = _draft_failed(evidence)
        if failed:
            raise failed
        if evidence.get("ok") is not True:
            raise Refusal("guide_unreadable",
                          "evidence.json does not record a completed draft")
        guides = _guides(path, evidence)
    except Refusal as refusal:
        return refusal_document(slug, refusal)
    return {
        "character": slug,
        "status": "ok",
        "summary": _summary(evidence),
        "guides": guides,
        "refusals": [],
        "counts": {},
        "built_at": "",
    }


def refusal_document(slug, refusal):
    return {
        "character": slug,
        "status": "refused",
        "summary": None,
        "guides": [],
        "refusals": [refusal.block()],
        "counts": {},
        "built_at": "",
    }
