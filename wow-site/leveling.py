"""leveling.py — dispatch the wow-leveling CLIs and shape their JSON as documents.

The site reaches `wow-leveling` the only way the module rules allow: it runs the
module's documented command line in a subprocess and reads the JSON it prints.
Nothing here imports a neighbour, opens its data files, or knows where a guide
lives; `wow-leveling/router/README.md` and each script's `__main__` contract are
the interface.

Three contracts shape this file:

* A tool refuses with exit 3 and a `{"ok": false, "refused": "<code>",
  "detail": "..."}` body, so a refusal is a value here and never an exception.
* `char_guide.py` is deliberately not dispatched. It shells out to Node and
  writes a guide folder, and a request path that writes is outside this module's
  contract. The route below is `forge_plan.py`'s chain, which reads.
* The armory has no quest log. `next_open_quests.py` refuses without a
  completed-quests file, so a visitor who supplies only a level gets the route
  plus a `quest_state_required` refusal that names the missing input. It is
  never filled from whichever state folder this host happens to hold: an
  operator's quest log is not a visitor's.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import absence
import character
import search

# Repo-relative entry points, per `wow-leveling/router/README.md`. The code
# resolves from the checkout that ships `wow-site` — one tree, one set of
# scripts — while the data each tool reads follows `NOTTHOTT_HOME`, exactly as
# the tools themselves resolve it.
CHECKOUT = Path(__file__).resolve().parents[1]
TOOLS = {
    "forge_plan": "wow-leveling/router/scripts/gps/forge_plan.py",
    "next_open_quests": "wow-leveling/router/scripts/gps/next_open_quests.py",
    "quest_endpoints": "wow-leveling/router/scripts/quest_endpoints.py",
}

MIN_LEVEL = 1
MAX_LEVEL = 60
# A validation vocabulary, legal for every player — not a setting. The request
# layer decides which one a visitor is; this tuple only says what is a faction.
LEGAL_FACTIONS = ("Alliance", "Horde")

MAX_QUEST_IDS = 25
TOOL_TIMEOUT = 20          # seconds; every tool answers in well under one
DETAIL_LIMIT = 600
CODE = re.compile(r"[a-z][a-z0-9_]*")

SITE = {
    "level_required": "A level is required: /plan/leveling?level=<1-60>.",
    "level_invalid": "The level must be a whole number from 1 to 60.",
    "faction_invalid": "The faction must be Alliance or Horde.",
    "character_invalid": "A character is a lowercase first-last slug.",
    "route_faction_unsupported":
        "The route tool this site runs prices the Alliance chain only; it "
        "has no flag for the other faction.",
    "quest_state_required":
        "No quest log was supplied. The armory has no quest log, and only an "
        "addon dump import writes a completed-quests file, so open quests "
        "cannot be answered from a level alone. The route below is complete.",
    "leveling_tool_missing":
        "This host has no wow-leveling command line at the repository root, so "
        "the plan cannot be built here.",
    "leveling_tool_timeout":
        "The leveling tool did not answer in time, so no plan was built.",
    "leveling_tool_failed":
        "The leveling tool could not be started on this host.",
    "leveling_tool_output":
        "The leveling tool printed something that is not the document this "
        "route reads.",
    "quest_pack_unavailable":
        "This host has no complete quest data pack, so a turn-in cannot be "
        "resolved here.",
    "ids_required": "At least one quest id is required: /plan/turnins?ids=1,2.",
    "ids_invalid": "Quest ids are whole numbers, comma separated.",
    "ids_too_many": f"At most {MAX_QUEST_IDS} quest ids per request.",
    "quest_name_ambiguous":
        "More than one quest carries that name; name one quest id to get its "
        "turn-in location.",
    "quest_name_unresolved":
        "No quest in this pack carries that name; check the title and ask again.",
    # The leveling CLIs name this host's files, folders and environment in
    # their own refusals, which is right for an operator at a terminal and
    # wrong for a page. Each code a visitor can reach gets a sentence here.
    "no_route_levels":
        "This host has no leveling route model, so no plan can be built here.",
    "route_levels_corrupt":
        "This host's leveling route model cannot be read, so no plan can be "
        "built here.",
    "no_faction_routes":
        "This host's leveling route model carries no Alliance chain, so no "
        "plan can be built here.",
    "no_state_folder":
        "No character state exists for that name on this host, so its open "
        "quests cannot be read.",
    "no_quest_state":
        "That character's state folder carries no completed-quests file, so "
        "its open quests cannot be read.",
    "quest_state_ambiguous":
        "That character's state folder carries more than one completed-quests "
        "file, so its open quests cannot be read.",
    "quest_state_corrupt":
        "That character's completed-quests file cannot be read, so its open "
        "quests cannot be presented.",
    "quest_state_shape":
        "That character's completed-quests file is not the documented shape, "
        "so its open quests cannot be presented.",
}

# A code whose detail names this host's files, folders, binaries or
# environment: the sentence above is the visitor's, and the tool's diagnostic
# stays in the process log. Request refusals keep their detail, because that
# detail names the field the visitor did not supply.
HOST_CODES = frozenset({
    "no_route_levels", "route_levels_corrupt", "no_faction_routes",
    "no_state_folder", "no_quest_state", "quest_state_ambiguous",
    "quest_state_corrupt", "quest_state_shape", "leveling_tool_missing",
    "leveling_tool_timeout", "leveling_tool_failed", "leveling_tool_output",
    "quest_pack_unavailable",
})


class Refusal(Exception):
    """A named refusal: a code from a tool or from `SITE`, plus a detail."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = detail

    def block(self):
        """The page's refusal: a sentence, and only a visitor's detail."""
        return {"code": self.code, "text": SITE.get(self.code, REFUSED_TEXT),
                "detail": "" if self.code in HOST_CODES else _clip(self.detail)}


REFUSED_TEXT = "The leveling tool refused this request by name."


# ---------------------------------------------------------------- dispatch

def _clip(detail):
    """One line, no host path, bounded — a refusal detail is page text."""
    text = " ".join(str(detail or "").split())
    root = str(search.module_root())
    text = text.replace(root + "/", "").replace(root, "<root>")
    return text[:DETAIL_LIMIT]


def _code(raw):
    """Pass a tool's code through only when it reads as a code."""
    text = str(raw or "")
    return text if CODE.fullmatch(text) else "leveling_tool_failed"


def tool_path(name):
    return CHECKOUT / TOOLS[name]


def run(name, args):
    """Run one documented CLI; a missing or failing binary is a named refusal."""
    path = tool_path(name)
    if not path.is_file():
        raise Refusal("leveling_tool_missing",
                      f"no {name} at wow-leveling/router/scripts "
                      f"(expected {TOOLS[name]} under the repository root)")
    env = dict(os.environ)
    try:
        return subprocess.run(
            [sys.executable, str(path), *args],
            cwd=str(search.module_root()), env=env,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=TOOL_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise Refusal("leveling_tool_timeout", f"{name} ran longer than {TOOL_TIMEOUT}s")
    except OSError as exc:
        raise Refusal("leveling_tool_failed", f"{name}: {exc}")


def payload(done, name):
    """The tool's JSON body, or the refusal it named in that body."""
    try:
        document = json.loads(done.stdout)
    except (TypeError, ValueError):
        document = None
    if isinstance(document, dict) and document.get("ok") is False:
        raise Refusal(_code(document.get("refused")), document.get("detail") or "")
    if done.returncode != 0:
        # The documented envelope is JSON; a non-zero exit without one is the
        # tool failing before it could name a refusal (a missing data file, for
        # one). Keep the tool's own words and its exit code, not a traceback.
        first = (done.stderr or "").strip().splitlines()
        raise Refusal("leveling_tool_failed",
                      f"{name} exited {done.returncode}: "
                      f"{first[0] if first else 'no output'}")
    if document is None:
        raise Refusal("leveling_tool_output", f"{name} printed no JSON document")
    return document


# ---------------------------------------------------------------- sections

def route_section(level, faction):
    """The level-ordered chain and its XP cost, from `forge_plan.py`."""
    if faction != "Alliance":
        raise Refusal("route_faction_unsupported",
                      f"forge_plan.py prices the Alliance chain; asked for {faction}")
    data = payload(run("forge_plan", ["--level", str(level), "--json"]),
                   "forge_plan")
    chain = data.get("chain")
    if not isinstance(chain, list):
        raise Refusal("leveling_tool_output", "forge_plan returned no chain list")
    return {
        "status": "ok",
        "tool": data.get("tool") or "forge_plan",
        "xp_needed_to_60": data.get("xp_needed_to_60"),
        "confidence": data.get("confidence") or {},
        "hours_reason": data.get("hours_reason"),
        "chain": [
            {"guide": row.get("guide") or "",
             "arrival": row.get("arrival"),
             "exit": row.get("exit"),
             "xp_in_levels": row.get("xp_in_levels")}
            for row in chain if isinstance(row, dict)
        ],
    }


def quests_section(level, faction, slug, zone=""):
    """Open quest work, from `next_open_quests.py` over one character's log.

    A zone, when the line names one, narrows the open list to quests granted
    in that zone. The tool refuses by name when the zone is not a zone of the
    build or the character has no state; the refusal is recorded, not guessed.
    """
    if slug is None:
        raise Refusal("quest_state_required",
                      "no completed-quests file was supplied for this request")
    if not character.valid_slug(slug):
        raise Refusal("character_invalid", f"character is not a lowercase first-last slug")
    argv = ["--level", str(level), "--faction", faction, "--char", slug, "--json"]
    if zone:
        argv += ["--zone", zone]
    data = payload(run("next_open_quests", argv), "next_open_quests")
    guides = data.get("guides")
    if not isinstance(guides, list):
        raise Refusal("leveling_tool_output", "next_open_quests returned no guides list")
    return {
        "status": "ok",
        "tool": data.get("tool") or "next_open_quests",
        "zone": zone or "",
        "guides": [
            {"guide": row.get("guide") or "",
             "arrival": row.get("arrival"),
             "exit": row.get("exit"),
             "done": row.get("done"),
             "total": row.get("total"),
             "open": [{"id": q.get("id"),
                       "title": (q.get("title") if q.get("title") not in (None, "")
                                 else absence.missing("not_recorded",
                                                      "next_open_quests",
                                                      text=absence.OPEN_QUESTS_UNRECORDED)),
                       "level": q.get("level"),
                       "startable": (q.get("startable") if q.get("startable") is not None
                                     else absence.missing("not_recorded",
                                                          "next_open_quests",
                                                          text=absence.OPEN_QUESTS_UNRECORDED))}
                      for q in (row.get("open") or []) if isinstance(q, dict)]}
            for row in guides if isinstance(row, dict)
        ],
        "cleared": [key for key in (data.get("cleared") or []) if isinstance(key, str)],
        "missing_guides": [key for key in (data.get("missing_guides") or [])
                           if isinstance(key, str)],
    }


def _section(builder, *args):
    """One section: its document, or its refusal recorded beside it."""
    try:
        return builder(*args), None
    except Refusal as refusal:
        return {"status": "refused", "refused": refusal.code,
                "detail": _clip(refusal.detail)}, refusal


# ---------------------------------------------------------------- documents

def plan(level, faction, slug=None, zone=""):
    """`leveling-plan`: the forward route, plus open quest work when it can be read."""
    route, route_refusal = _section(route_section, level, faction)
    quests, quest_refusal = _section(quests_section, level, faction, slug, zone)
    refusals = [refusal for refusal in (route_refusal, quest_refusal) if refusal]
    return {
        "level": level,
        "faction": faction,
        "character": slug,
        "route": route,
        "quests": quests,
        "refusals": [refusal.block() for refusal in refusals],
        "counts": {},
        "built_at": "",
    }


def leveling_refusal(code, detail="", level=None, faction=None, slug=None):
    """A `leveling-plan` document that is only the request refusal."""
    refusal = Refusal(code, detail)
    return {
        "level": level,
        "faction": faction,
        "character": slug,
        "route": {"status": "refused", "refused": code, "detail": _clip(detail)},
        "quests": {"status": "refused", "refused": code, "detail": _clip(detail)},
        "refusals": [refusal.block()],
        "counts": {},
        "built_at": "",
    }


def turnins(ids=None, names=None):
    """`quest-endpoints`: where each quest is accepted and handed in.

    Ids go to the tool directly. Names go through the tool's own `--names`,
    which resolves a title against the pack: one match becomes that id and takes
    the id path, several matches are every candidate with none picked, and no
    match is a named refusal. The parser never turns a title into an id, and
    this function does not guess one either.
    """
    if names:
        endpoints, picked, refusals = [], [], []
        for name in names:
            done = run("quest_endpoints", ["--names", name, "--json"])
            try:
                row = json.loads(done.stdout)
            except (TypeError, ValueError):
                row = None
            if not isinstance(row, dict):
                first = (done.stderr or "").strip().splitlines()
                raise Refusal("quest_pack_unavailable",
                              f"quest_endpoints exited {done.returncode}: "
                              f"{first[0] if first else 'no JSON'}")
            status = row.get("status")
            if status == "unique":
                found = (row.get("quests") or [None])[0]
                if not isinstance(found, dict):
                    raise Refusal("quest_pack_unavailable",
                                  f"quest_endpoints gave no quest for {name!r}")
                picked.append(found.get("id"))
                endpoints.append(_endpoint_row(found))
            elif status == "ambiguous":
                for found in row.get("quests") or []:
                    if isinstance(found, dict):
                        endpoints.append(_endpoint_row(found))
                refusals.append(Refusal(
                    "quest_name_ambiguous",
                    f"More than one quest is named {name!r}: "
                    + ", ".join(str(q.get("id")) for q in row.get("quests") or [])
                    + ". Name one id to get that quest's turn-in location."))
            elif status == "not_found":
                refusals.append(Refusal(
                    "quest_name_unresolved",
                    f"No quest in this pack is named {name!r}."))
            else:
                raise Refusal("quest_pack_unavailable",
                              f"quest_endpoints returned no status for {name!r}")
        return {
            "ids": picked,
            "names": list(names),
            "endpoints": endpoints,
            "unresolved": [],
            "refusals": [refusal.block() for refusal in refusals],
            "counts": {},
            "built_at": "",
        }
    if not ids:
        raise Refusal("ids_required", "At least one quest id is required.")
    done = run("quest_endpoints", ["--ids", ",".join(str(value) for value in ids),
                                   "--json"])
    try:
        rows = json.loads(done.stdout)
    except (TypeError, ValueError):
        rows = None
    if not isinstance(rows, list):
        first = (done.stderr or "").strip().splitlines()
        raise Refusal("quest_pack_unavailable",
                      f"quest_endpoints exited {done.returncode}: "
                      f"{first[0] if first else 'no JSON'}")
    resolved, unresolved = [], []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("error"):
            unresolved.append({"id": row.get("id"), "error": str(row["error"])})
            continue
        resolved.append(_endpoint_row(row))
    return {
        "ids": list(ids),
        "endpoints": resolved,
        "unresolved": unresolved,
        "refusals": [],
        "counts": {},
        "built_at": "",
    }


def _endpoint_row(row):
    """The page's row for one quest_endpoints.describe() result."""
    title = row.get("title") if row.get("title") not in (None, "") else \
        absence.missing("not_recorded", "quest_endpoints",
                        text=absence.QUEST_ENDPOINTS_UNRECORDED)
    return {
        "id": row.get("id"),
        "title": title,
        "level": row.get("level"),
        "accept": _endpoint(row.get("accept")),
        "turnin": _endpoint(row.get("turnin")),
        "granted_in": row.get("granted_in"),
        "zone_differs": (row.get("turnin_zone_differs_from_grant")
                         if row.get("turnin_zone_differs_from_grant") is not None
                         else absence.missing("not_recorded", "quest_endpoints",
                                              text=absence.QUEST_ENDPOINTS_UNRECORDED)),
    }


def _endpoint(node):
    if not isinstance(node, dict):
        return None
    point = node.get("point")
    if not (isinstance(point, list) and len(point) == 2):
        point = None
    return {
        "kind": node.get("kind"),
        "name": node.get("name"),
        "zone": node.get("zone"),
        "point": [float(value) for value in point] if point else None,
    }


def turnin_refusal(code, detail="", ids=None):
    return {
        "ids": list(ids or []),
        "endpoints": [],
        "unresolved": [],
        "refusals": [Refusal(code, detail).block()],
        "counts": {},
        "built_at": "",
    }
