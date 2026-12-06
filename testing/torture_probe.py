#!/usr/bin/env python3
"""torture_probe.py — ask the deployed site the questions players actually ask.

The walking skeleton of the dogfood loop: it takes the question corpus (real
questions, each with the forum post it came from), asks the deployed beta's
`/ask?q=` door, and records what came back in four outcomes rather than one:

    answered   the answer region rendered
    refused    a notice, with the sentence the site used
    searched   it fell through to the search page (no answer, no refusal)
    crashed    a 5xx, a 404, or a body that is not the site
    skipped    the site did not answer at all — not a defect, and no sighting

`answered` is not the same as `correct`, and this script does not pretend
otherwise: `truth` scoring needs an oracle per question, which is the card that
follows (`t_002bfa93`). What it can say today is which questions get no answer at
all — and that is already a fix list, because the site holds the data for most
of them.

A finding has two identities, documented in `docs/qa/torture/IDENTITY.md`:

    probe_key      the corpus id ("A01"). Never a hash of the question.
    question_hash  sha256 of the question text, for change detection only.
    defect_key     what the site did — surface, subject, symptom and facet,
                   every part observed. Never the corpus id or the question.

`docs/qa/torture/LEDGER.md` is the contract this file implements: where the
record lives, who may move a row, what a card must show before it closes, and
which assertion turns red. The ledger it writes is schema `torture-ledger/3`.

Modes
-----
  (no mode)               ask the corpus, fold the run into the ledger
  --self-test             classifier, identity, state machine, and one named
                          canary per ledger assertion
  --verify                the ledger's own gate; opens no socket
  --migrate               schema 2 -> schema 3, from recorded data only
  --explain KEY           the witness lines a card body needs; exit 2 unknown
  --card KEY              a ready-to-paste card body built from --explain;
                          files nothing
  --state KEY=STATE       the operator's moves: carded, fixed, accepted (and
                          `new`, which withdraws a card). `verified` is a run's
                          move and needs `--run <run_id>` naming a complete run.
  --report                rewrite `docs/qa/torture/README.md` between the
                          `<!-- ledger:view -->` markers from the last run and
                          the open rows; prose outside them is untouched
  --due                   is a run due? informational, prints the answer and
                          exits 0 either way (2 when the ledger cannot be read)

A run reads `next_due` before it asks anything. When it is not due it prints one
line (`skipped not due: next_due …`), writes nothing and exits 0; `--force`
overrides that, which is how a fix card gets its verifying run as soon as the
fix is deployed. `--tier probe` records a partial probe set: it may sight and
regress, never verify or orphan.

    python3 testing/torture_probe.py --base http://10.0.1.104:8080
    python3 testing/torture_probe.py --self-test
    python3 testing/torture_probe.py --verify
    python3 testing/torture_probe.py --explain 'ask:leveling#slot-missing:level'

Exit 0 when the run completed, 1 when the site was unreachable (nothing is
written), 2 on usage, a refused migration, or a ledger that fails `--verify`,
and 10 when the run wrote a new or a regressed row — the `hotfix_sweep.py`
convention a `SuccessExitStatus=10` unit relies on.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import math
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
LEDGER = ROOT / "docs" / "qa" / "torture" / "ledger.json"
README = ROOT / "docs" / "qa" / "torture" / "README.md"
SCHEMA = "torture-ledger/3"
LEGACY_SCHEMA = "torture-ledger/2"

# The two tiers a run can declare. A probe-tier run is a partial probe set: it
# may sight and regress, and the contract stops it there, because a probe that
# is not in the corpus cannot hold a fix closed.
TIERS = ("corpus", "probe")
OUTCOMES = ("answered", "refused", "searched", "crashed")
VERDICTS = ("right", "wrong", "unscored")
# The interval each cadence means. The ledger holds the policy; a timer only
# wakes the tool, which is why this table lives here and not in a unit file.
CADENCE = {
    "burst": timedelta(minutes=15),
    "nightly": timedelta(hours=24),
    "weekly": timedelta(days=7),
}
VIEW_MARKER = "<!-- ledger:view -->"
YIELDS_CAP = 50

# What each intent's answer should name. `None` means the answer is prose or a
# route rather than an entity page, so there is nothing to compare yet.
EXPECTED_KIND = {
    "item-source": "item",
    "quest-chain": "quest",
    "profession": "spell",
    "economy": None,
    "route": None,
    "state": None,
    "character": None,
}

ANSWER_REGION = re.compile(r'role="status"[^>]*>(.*?)</div>', re.S)
ENTITY = re.compile(r'href="/(item|quest|npc|spell|set)/(\d+)"')
NOTICE = re.compile(r'class="notice"[^>]*>(.*?)</(?:p|div)>', re.S)
SEARCH_PAGE = re.compile(r"<title>Search: ")
TITLE = re.compile(r"<title>(.*?)</title>", re.S)
REFUSAL_CODE = re.compile(r'data-refusal="([a-z0-9_]+)"')


# --- identity --------------------------------------------------------------
#
# The probe is keyed by the corpus id, not by a content hash: a hash of the
# normalised question merges two corpus rows that differ only in spacing, and
# the 63-row ledger would silently lose a probe. The text hash sits beside the
# id so a changed quote is visible without becoming a different probe.

PROBE_HASH_LEN = 16
PROBE_KEY_RE = re.compile(r"^\S+$")
STATES = ("new", "carded", "fixed", "verified", "regressed", "accepted",
          "orphaned")
# States that can only exist while a card owns the fix.
CARDED_STATES = ("carded", "fixed", "verified", "regressed")
# Owners, machine-readable, because the gate has to refuse a `verified` that no
# run earned.
OWNERS = ("run", "operator", "fix")
TRANSITION_OWNER = {
    "carded": "operator", "fixed": "fix", "verified": "run",
    "regressed": "run", "orphaned": "run", "accepted": "operator",
}

# The door names its capability in the refusal notice, and that prose is what
# a key has to read until `t_48eb19ae` puts a machine reason on the page. The
# map is frozen: a renamed capability gets an alias here, never a new key, and
# an unknown string falls back to a deterministic slug so the miss is visible
# in the ledger instead of crashing the run.
CAPABILITY_SLUGS = {
    'hold a conversation with history': 'chat',
    'search everything the database knows — items, quests, NPCs, spells, sets — and filter by kind': 'search',
    'item detail — stats, drops, vendors, quests, crafted': 'item',
    'item hover card': 'item-tooltip',
    'an item set — its pieces and what wearing 2/4/6 unlocks': 'item-set',
    'a spell — what it does, its ranks, what grants it': 'spell',
    'quest detail — objectives, rewards, gains (XP and reputation), quest items, description, completion text, sharable and difficulty, chain': 'quest',
    'NPC detail — level, faction, drops, vendor stock, quests': 'npc',
    'leveling chain, "what next at 43"': 'leveling',
    'leveling chain': 'leveling',
    'turn-in locations': 'turnins',
    'route and open quests by level': 'open-quests',
    "a drafted guide from a character's state": 'drafted-guide',
    'purse plan, "what should I craft with 500g"': 'auction-plan',
    'plan verdict, and the snapshot it stands on': 'auction-report',
    'per-craft margins': 'recipe-flips',
    'which professions pay on this book, and why it is not a tier list': 'profession-gold',
    'flip scan': 'flip-scan',
    'vendor watch': 'vendor-watch',
    'install the Notthott.bot Addon': 'addon-install',
    'what changed between two client builds, and when': 'timeline',
    'the talent trees, and what a talent point buys — all nine classes, at any level': 'talents',
    'who runs this, and why': 'about',
    'who made this possible, and how does something get on that list': 'thanks',
    'how an answer is made': 'how',
    'what this site cannot answer, and why': 'gaps',
    'what is being built next, and where each item stands': 'roadmap',
    'upload a Notthott.bot Addon dump, see your characters': 'dump-upload',
    'professions, reputations, quest log': 'character',
}

# Route titles are prose too. Map the ones the ask door can answer to the same
# capability slugs, and keep the prefixes first because a search title carries
# the question.
ROUTE_SLUGS = {
    "leveling plan": "leveling",
    "which professions pay": "profession-gold",
    "turn-in locations": "turnins",
    "open quests": "open-quests",
    "ask": "ask",
    "search": "search",
    "not found": "not-found",
    "error": "error",
    "internal server error": "error",
}
ROUTE_PREFIXES = (("Search:", "search"), ("Ask \u2014", "ask"))

# "Nothing here reads …" / "That reads as <capability>, but it needs <fields>."
SLOT_MISSING = re.compile(
    r"That reads as (?P<cap>.+?), but it needs (?P<fields>.+?)\.", re.S)
AMBIGUOUS = re.compile(r"fits more than one answer", re.I)


def _slug(text: str, default: str = "unknown") -> str:
    """A key-safe token: lowercase, non-alphanumerics collapsed to '-'."""
    token = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return token or default


def _subject(text: str) -> str:
    """The door's own capability name as a key token, through the frozen map."""
    spoken = " ".join((text or "").split())
    return CAPABILITY_SLUGS.get(spoken) or _slug(spoken)


def _route_slug(title: str) -> str:
    """The page that answered, as a key token.

    Only a frozen vocabulary of page titles becomes a facet. A search title
    carries the question, so its prefix decides; an unknown title becomes
    `unknown`, never a slug of its prose — otherwise a reflected query could
    put question text inside a defect key.
    """
    page = " ".join((title or "").split())
    for prefix, token in ROUTE_PREFIXES:
        if page.startswith(prefix):
            return token
    base = page.split(" \u2014 ")[0].strip().lower()
    return ROUTE_SLUGS.get(base, "unknown")


def probe_identity(row: dict) -> tuple[str, str]:
    """(probe_key, question_hash) for one corpus row.

    The probe key is the corpus id — opaque and stable across a reworded
    question, a reordered corpus or a re-punctuated line. The hash is only a
    change detector; it must never be joined on.
    """
    key = str(row.get("id") or "").strip()
    if not PROBE_KEY_RE.match(key):
        raise ValueError(f"corpus row has no usable id: {row.get('id')!r}")
    question = row.get("quote") or row.get("title") or ""
    return key, hashlib.sha256(question.encode("utf-8")).hexdigest()[:PROBE_HASH_LEN]


def load_corpus(path: Path) -> list[dict]:
    """The corpus rows, refusing duplicate ids: identity starts here."""
    document = json.loads(path.read_text(encoding="utf-8"))
    rows = document if isinstance(document, list) else document.get("questions") or []
    ids = [str(row.get("id") or "") for row in rows]
    duplicated = sorted({key for key in ids if ids.count(key) > 1})
    if duplicated:
        raise ValueError(f"corpus ids are not unique: {', '.join(duplicated)}")
    return rows


def split_key(key: str) -> dict:
    """Parse a defect key into the fields the ledger stores.

    Grammar (documented in IDENTITY.md):

        ask:<subject>#<symptom>[:<facet>]
        answer:<subject>#<symptom>[:<facet>]
        http:<status-class>:<route>

    The transport surface has no symptom: its class is the subject and the
    page it came from is the facet.
    """
    surface, sep, rest = key.partition(":")
    if not sep or not rest:
        raise ValueError(f"defect key has no surface: {key!r}")
    if surface == "http":
        status_class, sep2, route = rest.partition(":")
        if not sep2 or not status_class or not route:
            raise ValueError(f"http defect key needs a class and a route: {key!r}")
        return {"surface": surface, "subject": status_class, "symptom": "",
                "facet": route}
    if surface not in ("ask", "answer"):
        raise ValueError(f"unknown defect surface in {key!r}")
    subject, sep2, rest = rest.partition("#")
    if not sep2 or not subject:
        raise ValueError(f"{surface} defect key has an empty subject: {key!r}")
    symptom, _, facet = rest.partition(":")
    if not symptom:
        raise ValueError(f"{surface} defect key has an empty symptom: {key!r}")
    return {"surface": surface, "subject": subject, "symptom": symptom,
            "facet": facet}


def notice_text(body: str) -> str:
    """The notice's words, tags stripped and entities decoded, for facet reads."""
    hit = NOTICE.search(body or "")
    if not hit:
        return ""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", hit.group(1))).split())


def _field_facet(fields: str) -> str:
    """The missing slot(s), normalised and sorted: 'Level' -> 'level'."""
    parts = [ _slug(part) for part in re.split(r",|\band\b", fields or "")
              if part.strip() ]
    return ",".join(sorted(set(parts))) or "unknown"


def refusal_key(body: str) -> str:
    """The ask door's refusal as one defect key, from the words it used."""
    words = notice_text(body)
    slot = SLOT_MISSING.search(words)
    if slot:
        return f"ask:{_subject(slot.group('cap'))}#slot-missing:{_field_facet(slot.group('fields'))}"
    if AMBIGUOUS.search(words):
        return "ask:multi#ambiguous"
    return "ask:unrouted#unreadable"


def defects_of(result: dict, body: str = "") -> list[str]:
    """Every defect this one response evidences, sorted.

    Orthogonal checks, not one outcome: an answer page can carry a machine
    refusal code and an entity of the wrong kind in the same response. A
    timeout (`status == 0`) is infrastructure, never a defect.
    """
    status = int(result.get("status") or 0)
    outcome = result.get("outcome") or ""
    if status == 0 or outcome == "skipped":
        return []
    title = result.get("route") or route_of(body)
    route = _route_slug(title)
    keys: list[str] = []

    # transport
    if status >= 500:
        keys.append(f"http:5xx:{route}")
    elif status == 404 or "Not found" in title:
        keys.append(f"http:404:{route}")
    elif 400 <= status < 500:
        keys.append(f"http:4xx:{route}")
    elif outcome == "crashed":
        # HTTP 200 with a body that is not the site: one proxy bug, not one bug
        # per byte count, so the key carries the route and nothing volatile.
        keys.append(f"http:200:{route}")

    # routing / reading
    if outcome == "searched":
        keys.append("ask:unrouted#no-route")
    elif outcome == "refused":
        keys.append(refusal_key(body))

    # the answer's own reason and the kind it named
    if outcome == "answered":
        code = REFUSAL_CODE.search(body or "")
        if code:
            keys.append(f"answer:{route}#reason:{_slug(code.group(1))}")
        if result.get("verdict") == "wrong":
            entity = str(result.get("entity") or "")
            got = entity.strip("/").split("/")[0] if entity else "unknown"
            keys.append(f"answer:{route}#wrong-kind:{_slug(got)}")
    return sorted(set(keys))


def blank_defect(key: str, run_at: str, tier: str = "corpus") -> dict:
    """A new ledger row for one defect key."""
    fields = split_key(key)
    return {"defect_key": key, **fields, "tier": tier, "state": "new",
            "first_seen": run_at, "last_seen": run_at, "since": run_at,
            "sightings": [], "card": None, "fix": None, "transitions": []}


def _transition(defect: dict, at: str, to: str, why: str, *,
                by: str = "run", run_id: str | None = None,
                reopen: bool = False) -> None:
    """Append one transition and move `since` with it.

    `by` is the owner the gate checks: a run earns a state, a person records a
    card, a fix records a commit. A transition without an owner is exactly the
    claim the gate exists to refuse.
    """
    defect["transitions"].append({
        "at": at, "from": defect["state"], "to": to, "by": by,
        "run_id": run_id, "reopen": reopen, "why": why,
        "card": defect.get("card")})
    defect["since"] = at


def fold(defects: list[dict], results: list[dict], *, run_id: str,
         run_at: str, corpus_ids: set[str], complete: bool,
         tier: str = "corpus") -> tuple[list[dict], dict]:
    """Fold one run into the standing defects.

    Returns (defects in key order, counts). A repeat appends a sighting rather
    than a row. A sighting on `fixed`/`verified` flips to `regressed` and marks
    the card for reopening. `verified` is earned only by a *complete*
    `corpus`-tier run that passes every live probe the defect has (at least
    one); a probe-tier run may sight and regress but never close a row. A
    defect whose probes all left the corpus becomes `orphaned`. A sighting
    dedupes on `(run_id, probe_key)`, so a retry cannot double-count.
    """
    by_key = {d["defect_key"]: d for d in defects}
    counts = {"new": 0, "returned": 0, "regressed": 0, "verified": 0,
              "orphaned": 0, "new_keys": []}
    observed: set[str] = set()
    ran = {str(r.get("probe_key")) for r in results}
    earns = complete and tier == "corpus"

    for result in results:
        probe = str(result.get("probe_key") or "")
        for key in result.get("defect_keys") or []:
            observed.add(key)
            defect = by_key.get(key)
            if defect is None:
                defect = blank_defect(key, run_at, tier)
                by_key[key] = defect
                counts["new"] += 1
                counts["new_keys"].append(key)
            signature = (run_id, probe)
            if not any((s.get("run_id"), s.get("probe_key")) == signature
                       for s in defect["sightings"]):
                defect["sightings"].append({"run_id": run_id, "run_at": run_at,
                                            "probe_key": probe})
            if run_at > defect["last_seen"]:
                defect["last_seen"] = run_at
            if defect["state"] == "orphaned":
                # Its probe came back. A carded defect is still broken until a
                # full run says otherwise; an uncarded one is merely new again.
                target = "regressed" if defect.get("card") else "new"
                _transition(defect, run_at, target,
                            "a probe for this defect returned to the corpus",
                            run_id=run_id, reopen=bool(defect.get("card")))
                defect["state"] = target
                # A returning key already has a row. It is a state move, not a
                # birth, so it never lands in `new_keys` — otherwise the
                # append-only reconstruction would count one row twice.
                counts["regressed" if target == "regressed" else "returned"] += 1
            elif defect["state"] in ("fixed", "verified"):
                _transition(defect, run_at, "regressed",
                            f"a sighting on a defect marked {defect['state']}",
                            run_id=run_id, reopen=True)
                defect["state"] = "regressed"
                counts["regressed"] += 1

    for defect in by_key.values():
        if defect["defect_key"] in observed:
            continue
        live = sorted({str(s.get("probe_key")) for s in defect["sightings"]
                       if str(s.get("probe_key")) in corpus_ids})
        if not live:
            if earns and defect["state"] not in ("accepted", "orphaned"):
                _transition(defect, run_at, "orphaned",
                            "no probe for this defect remains in the corpus",
                            run_id=run_id)
                defect["state"] = "orphaned"
                counts["orphaned"] += 1
            continue
        if not earns or not all(probe in ran for probe in live):
            continue
        if defect["state"] in ("fixed", "regressed"):
            _transition(defect, run_at, "verified",
                        f"a complete run passed all {len(live)} live probe(s)",
                        run_id=run_id)
            defect["state"] = "verified"
            counts["verified"] += 1
        elif defect["state"] == "orphaned" and defect.get("card"):
            _transition(defect, run_at, "verified",
                        f"a complete run passed all {len(live)} re-added probe(s)",
                        run_id=run_id)
            defect["state"] = "verified"
            counts["verified"] += 1

    ordered = sorted(by_key.values(), key=lambda d: d["defect_key"])
    for defect in ordered:
        defect["sightings"].sort(
            key=lambda s: (s.get("run_at") or "", s.get("probe_key") or "",
                           s.get("run_id") or ""))
    counts["new_keys"].sort()
    return ordered, counts


# --- probing ---------------------------------------------------------------

def outcome_of(status: int, body: str) -> tuple[str, str]:
    """(outcome, the site's own words) for one response.

    Order matters. The ask door wraps *every* answer in a `role="status"`
    region, refusals and menus included, so the region alone proves nothing:
    a notice is a refusal, the search page is a fall-through, and only what is
    left is an answer. An answer page can still carry a machine `data-refusal`
    reason (the leveling route says so when no quest log was supplied); that is
    recorded as a defect of its own, not as a guess about correctness.
    """
    if status >= 500:
        return "crashed", f"HTTP {status}"
    title = route_of(body)
    notice = NOTICE.search(body)
    words = re.sub(r"<[^>]+>", "", notice.group(1)).strip()[:200] if notice else ""
    if title.startswith("Ask \u2014 "):
        return "refused", words or "the ask door offered a menu"
    if title.startswith("Search: "):
        return "searched", words or "fell through to the search page"
    if "Not found" in title:
        return "crashed", f"404 page: {title}"
    if ANSWER_REGION.search(body):
        return "answered", words
    return "crashed", f"unrecognised body (HTTP {status}, {len(body)} bytes)"


def route_of(body: str) -> str:
    """The page a response came from, from its title: 'Leveling plan - Notthott'."""
    hit = TITLE.search(body)
    if not hit:
        return ""
    return " ".join(hit.group(1).split())


def named_entity(body: str) -> tuple[str, str] | None:
    region = ANSWER_REGION.search(body)
    scope = region.group(1) if region else body
    hit = ENTITY.search(scope)
    return (hit.group(1), hit.group(2)) if hit else None


def ask(base: str, question: str, timeout: int) -> tuple[int, str]:
    url = f"{base.rstrip('/')}/ask?q={urllib.parse.quote(question)}"
    request = urllib.request.Request(url, headers={"User-Agent": "notthott-torture/0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, f"{type(exc).__name__}: {exc}"


def probe(base: str, row: dict, timeout: int) -> dict:
    # The player's own words, not the forum thread's title: a title is written
    # for the thread list ("50 to 60 help"), a quote is what was actually typed,
    # and a loop that probes titles measures the wrong register.
    question = row.get("quote") or row.get("title") or ""
    key, question_hash = probe_identity(row)
    status, body = ask(base, question, timeout)
    if status == 0:
        # The site did not answer at all. That is infrastructure, not a defect:
        # an outage must never file a bug against the page it never served.
        outcome, detail = "skipped", body[:160]
    else:
        outcome, detail = outcome_of(status, body)
    entity = named_entity(body) if outcome == "answered" else None
    expected = EXPECTED_KIND.get(row.get("intent") or "")
    # A named entity of the wrong kind is the one correctness signal this
    # skeleton can make without an oracle. A matching kind is still not proof
    # the answer is right, so it stays `unscored` and says `right-kind` in the
    # detail; `unscored` is never a pass.
    verdict, verdict_detail = None, None
    if outcome == "answered":
        verdict = "unscored"
        if expected and entity:
            if entity[0] == expected:
                verdict_detail = "right-kind"
            else:
                verdict, verdict_detail = "wrong", "wrong-kind"
    result = {
        "id": row.get("id"),
        "probe_key": key,
        "question_hash": question_hash,
        "route": route_of(body),
        "family": row.get("family"),
        "intent": row.get("intent"),
        "question": question,
        "title": row.get("title"),
        "source": row.get("url"),
        "status": status,
        "outcome": outcome,
        "detail": detail,
        "entity": f"/{entity[0]}/{entity[1]}" if entity else None,
        "expected_kind": expected,
        "expected": None,
        "oracle": None,
        "got": {"route": route_of(body), "detail": detail},
        "verdict": verdict,
        "verdict_detail": verdict_detail,
    }
    result["defect_keys"] = defects_of(result, body)
    return result


# --- ledger ----------------------------------------------------------------

def read_ledger(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_ledger(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _repo_relative(path: Path) -> str:
    """The path as the ledger stores it: repo-relative when it can be."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def corpus_record(path: Path) -> dict:
    """`corpus` is an object, not a path: a reworded corpus changes every
    measurement after it, and the sha256 is what makes that visible."""
    return {"path": _repo_relative(path), "sha256": sha256_file(path)}


def parse_ts(value) -> datetime | None:
    """A timezone-aware instant, or None. A naive stamp is not an instant."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        return None
    return stamp.astimezone(timezone.utc)


def iso(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).isoformat(timespec="seconds")


def zulu(value) -> str:
    """A timestamp as an operator reads it: `...Z`, seconds."""
    stamp = value if isinstance(value, datetime) else parse_ts(value)
    if stamp is None:
        return "\u2014"
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def add_interval(run_at: str, cadence: str) -> str | None:
    stamp, step = parse_ts(run_at), CADENCE.get(cadence)
    if stamp is None or step is None:
        return None
    return iso(stamp + step)


def rates(results: list[dict], outcomes: dict, verdicts: dict) -> tuple[float, float]:
    """(answer_rate, pass_rate). Two rates because one lies: answering more
    questions while judging none looks like progress if you report one number."""
    total = len(results)
    if not total:
        return 0.0, 0.0
    return (round(outcomes.get("answered", 0) / total, 3),
            round(verdicts.get("right", 0) / total, 3))


def tallies(results: list[dict]) -> tuple[dict, dict]:
    outcomes: dict[str, int] = {}
    verdicts = {name: 0 for name in VERDICTS}
    for item in results:
        outcome = item.get("outcome")
        outcomes[str(outcome)] = outcomes.get(str(outcome), 0) + 1
        verdict = item.get("verdict")
        if verdict in verdicts:
            verdicts[verdict] += 1
    return outcomes, verdicts


def family_counts(results: list[dict]) -> dict:
    """Per-family totals, in key order, from the results' own `family` field."""
    families: dict[str, dict] = {}
    for item in results:
        name = str(item.get("family") or "unknown")
        row = families.setdefault(name, {
            "probes": 0, "answered": 0, "refused": 0, "searched": 0,
            "crashed": 0, "right": 0, "wrong": 0, "unscored": 0})
        row["probes"] += 1
        outcome = item.get("outcome")
        if outcome in OUTCOMES:
            row[outcome] += 1
        verdict = item.get("verdict")
        if verdict in VERDICTS:
            row[verdict] += 1
    return dict(sorted(families.items()))


def yield_row(document: dict, *, new_keys: list[str], changes: dict) -> dict:
    """The `yields` row for one run, from that run's own recorded results."""
    return {
        "run_at": document["run_at"],
        "run_id": document["run_id"],
        "complete": document["complete"],
        "tier": document["tier"],
        "probes": document["probes"],
        "outcomes": document["outcomes"],
        "verdicts": document["verdicts"],
        "families": family_counts(document["results"]),
        "answer_rate": document["answer_rate"],
        "pass_rate": document["pass_rate"],
        "new_classes": len(new_keys),
        "new_keys": list(new_keys),
        "regressed": changes.get("regressed", 0),
        "verified": changes.get("verified", 0),
        "orphaned": changes.get("orphaned", 0),
    }


def last_complete_yield(document: dict) -> dict | None:
    """The newest row a complete `corpus`-tier run wrote.

    A legacy row carries no `complete` because nobody recorded it, so it can
    never be the run that sets the next due date — a guess there would move the
    schedule on evidence that does not exist.
    """
    for row in reversed(document.get("yields") or []):
        if row.get("legacy"):
            continue
        if row.get("complete") is True and row.get("tier") == "corpus":
            return row
    return None


def due_message(document: dict, now: datetime | None = None) -> str:
    """One line: whether a run is due, and how far away the boundary is."""
    now = now or datetime.now(timezone.utc)
    due = parse_ts(document.get("next_due"))
    if due is None:
        return ("due: no complete run yet "
                "(next_due is null)")
    minutes = math.ceil(abs((due - now).total_seconds()) / 60)
    if now >= due:
        return f"due: next_due {zulu(due)}, {minutes}m past"
    return f"not due: next_due {zulu(due)}, {minutes}m away"


# --- the run ---------------------------------------------------------------

def run(base: str, corpus: Path, out: Path, timeout: int, limit: int,
        migrate: bool = False, *, tier: str = "corpus", force: bool = False,
        now: datetime | None = None) -> int:
    rows = load_corpus(corpus)
    every = len(rows)
    if limit:
        rows = rows[:limit]
    if not rows:
        print(f"no probes in {corpus}", file=sys.stderr)
        return 2

    previous = read_ledger(out)
    if previous and previous.get("schema") != SCHEMA:
        print(f"REFUSED: {out} is schema {previous.get('schema') or 'v1'}; "
              "run --migrate first", file=sys.stderr)
        return 2

    # The ledger is the cadence authority; a timer only wakes it. A declined
    # tick writes nothing and exits 0, so "nothing to do" never reads like a
    # run that found nothing.
    if previous and not force:
        printed = due_message(previous, now)
        if printed.startswith("not due"):
            print(f"skipped {printed}")
            return 0

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = [probe(base, row, timeout) for row in rows]
    outcomes, verdicts = tallies(results)
    answer_rate, pass_rate = rates(results, outcomes, verdicts)

    total = len(results)
    answered_any = any(item["status"] != 0 for item in results)
    complete = bool(not limit and total == every
                    and all(item["status"] != 0 for item in results))

    if not answered_any:
        # Exit 1 writes no row at all: an outage is not evidence, and a ledger
        # that recorded one would look like a measurement that found nothing.
        print("SKIPPED: the site did not answer; nothing written, cadence left "
              "alone", file=sys.stderr)
        return 1

    run_id = hashlib.sha256(f"{started}|{base}".encode("utf-8")).hexdigest()[:PROBE_HASH_LEN]
    standing = copy.deepcopy(previous.get("defects") or [])
    defects, changes = fold(standing, results, run_id=run_id, run_at=started,
                            corpus_ids={str(row.get("id")) for row in rows},
                            complete=complete, tier=tier)

    document = {
        "schema": SCHEMA,
        "corpus": corpus_record(corpus),
        "run_at": started,
        "run_id": run_id,
        "tier": tier,
        "complete": complete,
        "base": base,
        "probes": total,
        "outcomes": outcomes,
        "verdicts": verdicts,
        "answer_rate": answer_rate,
        "pass_rate": pass_rate,
        "cadence": previous.get("cadence") or "burst",
        "cadence_since": previous.get("cadence_since") or started,
        "next_due": previous.get("next_due"),
        "carried_in": sorted(previous.get("carried_in") or []),
        "retired": copy.deepcopy(previous.get("retired") or []),
        "results": results,
        "defects": defects,
    }
    history = [row for row in (previous.get("yields") or [])][-YIELDS_CAP:]
    row = yield_row(document, new_keys=changes["new_keys"], changes=changes)
    history.append(row)
    document["yields"] = history[-YIELDS_CAP:]

    # Only a complete corpus run moves the schedule. A skipped or `--limit`-ed
    # run leaves next_due where it was, so the next tick still asks.
    if complete and tier == "corpus":
        document["next_due"] = add_interval(started, document["cadence"])
    write_ledger(out, document)

    print(f"{total} probes against {base} at {started}")
    for name in ("answered", "refused", "searched", "crashed", "skipped"):
        if outcomes.get(name):
            print(f"  {name:<9} {outcomes[name]:>3}")
    if any(item.get("verdict_detail") for item in results):
        details: dict[str, int] = {}
        for item in results:
            if item.get("verdict_detail"):
                details[item["verdict_detail"]] = details.get(item["verdict_detail"], 0) + 1
        print("  " + ", ".join(f"{name} {count}"
                               for name, count in sorted(details.items())))
    print(f"  answer rate {answer_rate:.1%}  ·  pass rate {pass_rate:.1%}"
          f"  ·  ledger {out}")
    print(f"\n{len(defects)} defect(s): {changes['new']} new, "
          f"{changes['regressed']} regressed, {changes['verified']} verified, "
          f"{changes['orphaned']} orphaned")
    for defect in defects:
        if not any(s.get("run_id") == run_id for s in defect["sightings"]):
            continue
        print(f"  {defect['defect_key']:<34} {defect['state']:<9} "
              f"{len(defect['sightings']):>2} sighting(s)  card {defect.get('card') or '—'}")
    if changes.get("returned"):
        print(f"  {changes['returned']} row(s) sighted again after being orphaned")
    for defect in defects:
        last = (defect.get("transitions") or [{}])[-1]
        if defect["state"] == "regressed" and last.get("at") == started:
            print(f"  REGRESSED {defect['defect_key']}: reopen "
                  f"{defect.get('card') or 'its card'}", file=sys.stderr)

    failures = [r for r in results if r["outcome"] in ("searched", "crashed")]
    if failures:
        print("\nno answer at all (the fix list):")
        for item in failures[:10]:
            print(f"  {item['id']} [{item['family']}] {item['question'][:64]}")
            print(f"      {item['outcome']}: {item['detail'][:90]}")

    # A finding tick is a delivered report; a quiet one is green.
    return 10 if changes["new"] or changes["regressed"] else 0


# --- the ledger's own gate --------------------------------------------------

def ledger_errors(document: dict, corpus_path: Path,
                  readme_path: Path | None = None) -> list[str]:
    """Every way this ledger disagrees with itself, tagged by assertion.

    Each message starts with the assertion's name so a canary can require its
    own reason and a reader can see which rule went red without a lookup.
    """
    errors: list[str] = []

    def want(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    want(document.get("schema") == SCHEMA,
         f"schema: {document.get('schema')!r} is not {SCHEMA!r}")

    # corpus: an object, and the hash is the file we are holding.
    corpus = document.get("corpus")
    want(isinstance(corpus, dict), f"corpus: {corpus!r} is not an object")
    if isinstance(corpus, dict):
        want(bool(corpus.get("path")), "corpus: no path")
        want(re.fullmatch(r"[0-9a-f]{64}", str(corpus.get("sha256") or ""))
             is not None, "corpus: sha256 is not 64 hex")
        if corpus_path.is_file() and corpus.get("sha256"):
            want(corpus["sha256"] == sha256_file(corpus_path),
                 "corpus: sha256 does not match the corpus file in this checkout")

    want(document.get("tier") in TIERS,
         f"tier: {document.get('tier')!r} is not one of {TIERS}")
    want(isinstance(document.get("complete"), bool),
         f"complete: {document.get('complete')!r} is not a bool")

    rows = load_corpus(corpus_path)
    corpus_by_id = {str(row.get("id")): row for row in rows}
    results = document.get("results") or []
    probes = document.get("probes")
    want(probes == len(results), f"arithmetic: probes {probes!r} != {len(results)} result rows")
    outcomes = document.get("outcomes") or {}
    want(isinstance(outcomes, dict), "arithmetic: outcomes is not an object")
    unknown = sorted(set(outcomes) - set(OUTCOMES) - {"skipped"})
    want(not unknown, f"arithmetic: outcomes carries unknown key(s) {unknown}")
    want(sum(outcomes.values()) == len(results),
         f"arithmetic: outcome counts sum to {sum(outcomes.values())}, want {len(results)}")
    verdicts = document.get("verdicts") or {}
    want(isinstance(verdicts, dict), "arithmetic: verdicts is not an object")
    want(set(verdicts) == set(VERDICTS),
         f"verdicts: keys are {sorted(verdicts)}, want {list(VERDICTS)}")
    answered = outcomes.get("answered", 0)
    want(sum(verdicts.values()) == answered,
         f"verdicts: counts sum to {sum(verdicts.values())}, want answered {answered}")
    if results:
        want(document.get("answer_rate") == round(answered / len(results), 3),
             "arithmetic: answer_rate does not follow from outcomes")
        want(document.get("pass_rate") == round(verdicts.get("right", 0) / len(results), 3),
             "arithmetic: pass_rate does not follow from the right count")
    else:
        want(document.get("answer_rate") == 0.0, "arithmetic: answer_rate on no probes")
        want(document.get("pass_rate") == 0.0, "arithmetic: pass_rate on no probes")

    # results: one row per probe, one key per probe, one verdict vocabulary.
    seen_probes: set[str] = set()
    for item in results:
        where = f"result {item.get('id')!r}"
        key = str(item.get("probe_key") or "")
        want(bool(key), f"identity: {where} has no probe_key")
        want(key == str(item.get("id")), f"identity: {where} probe_key {key!r} is not its id")
        want(key not in seen_probes, f"identity: {where} repeats probe_key {key!r}")
        seen_probes.add(key)
        want(re.fullmatch(r"[0-9a-f]{16}", str(item.get("question_hash") or ""))
             is not None, f"identity: {where} question_hash is not 16 hex")
        keys = item.get("defect_keys")
        want(isinstance(keys, list), f"identity: {where} defect_keys is not a list")
        for defect_key in keys or []:
            try:
                split_key(defect_key)
            except ValueError as exc:
                errors.append(f"identity: {where}: {exc}")
            for other in seen_probes:
                if re.search(rf"\b{re.escape(other)}\b", defect_key):
                    errors.append(f"identity: {where}: defect_key names probe id {other}")
        outcome = item.get("outcome")
        want(outcome in OUTCOMES or outcome == "skipped",
             f"outcome: {where} outcome {outcome!r}")
        verdict = item.get("verdict")
        want(verdict is None or verdict in VERDICTS,
             f"verdicts: {where} verdict {verdict!r}")
        want((verdict is None) == (outcome != "answered"),
             f"verdicts: {where} carries {verdict!r} with outcome {outcome!r}")
        for field in ("expected", "oracle", "got"):
            want(field in item, f"oracle: {where} has no {field!r} key")
        if item.get("status") == 0 or outcome == "skipped":
            want(not keys, f"identity: {where} is a skip but carries a defect")

    # yields: legacy rows are history; every other row is a complete record.
    history = document.get("yields") or []
    want(bool(history), "header: the ledger has no yields row")
    for row in history:
        if row.get("legacy"):
            continue
        where = f"yields run {row.get('run_id')!r}"
        for field in ("run_at", "run_id", "complete", "tier", "probes",
                      "outcomes", "verdicts", "families", "answer_rate",
                      "pass_rate", "new_classes", "new_keys", "regressed",
                      "verified", "orphaned"):
            want(field in row, f"header: {where} has no {field!r}")
        families = row.get("families") or {}
        want(isinstance(families, dict), f"header: {where} families is not an object")
        if isinstance(families, dict):
            want(sum(int(f.get("probes") or 0) for f in families.values())
                 == row.get("probes"), f"header: {where} family probes do not sum")
            want(sum(int(f.get("answered") or 0) for f in families.values())
                 == (row.get("outcomes") or {}).get("answered", 0),
                 f"header: {where} family answered does not sum")
            want(sum(int(f.get("right") or 0) for f in families.values())
                 == (row.get("verdicts") or {}).get("right", 0),
                 f"header: {where} family right does not sum")

    last = history[-1] if history else {}
    for field in ("run_at", "run_id", "complete", "tier", "probes", "outcomes",
                  "verdicts", "answer_rate", "pass_rate"):
        want(document.get(field) == last.get(field),
             f"header: {field} is {document.get(field)!r}, yields[-1] has {last.get(field)!r}")

    # states, transitions and their owners
    defects = document.get("defects") or []
    want(bool(defects) or bool(document.get("retired")),
         "state: the ledger holds no defects")
    by_key: dict[str, dict] = {}
    complete_runs = {row.get("run_id"): row for row in history
                     if row.get("complete") is True and row.get("tier") == "corpus"}
    complete_stamps = [stamp for stamp in
                       (parse_ts(row.get("run_at")) for row in complete_runs.values())
                       if stamp is not None]
    last_complete_at = max(complete_stamps, default=None)

    for defect in defects:
        key = str(defect.get("defect_key") or "")
        where = f"defect {key!r}"
        try:
            fields = split_key(key)
        except ValueError as exc:
            errors.append(f"identity: {where}: {exc}")
            continue
        want(key not in by_key, f"identity: {where} is duplicated")
        by_key[key] = defect
        for name, value in fields.items():
            want(defect.get(name) == value,
                 f"identity: {where} field {name} is {defect.get(name)!r}, want {value!r}")
        state = defect.get("state")
        want(state in STATES, f"state: {where} state {state!r} is not in STATES")
        want(defect.get("tier") in TIERS,
             f"state: {where} tier {defect.get('tier')!r} is not one of {TIERS}")
        want(bool(defect.get("first_seen")), f"state: {where} has no first_seen")
        want(defect.get("first_seen", "") <= defect.get("last_seen", ""),
             f"state: {where} first_seen is after last_seen")
        want(parse_ts(defect.get("since")) is not None,
             f"state: {where} has no parsable since")
        sightings = defect.get("sightings") or []
        want(bool(sightings), f"state: {where} has no sightings")
        signatures = set()
        for sighting in sightings:
            signature = (sighting.get("run_id"), sighting.get("probe_key"))
            want(all(signature), f"state: {where} sighting lacks run_id/probe_key")
            want(signature not in signatures, f"state: {where} duplicates a sighting {signature}")
            signatures.add(signature)
            want(bool(sighting.get("run_at")), f"state: {where} sighting lacks run_at")
        if state in CARDED_STATES:
            want(bool(defect.get("card")), f"card: {where} is {state} without a card")
        if state == "fixed":
            fix = defect.get("fix")
            want(isinstance(fix, dict) and bool(fix.get("commit")) and bool(fix.get("at")),
                 f"state: {where} is fixed without a fix.commit")
            since = parse_ts(defect.get("since"))
            if last_complete_at and since and since < last_complete_at:
                errors.append(
                    f"stale-fix: {where} has been fixed since {defect.get('since')}, "
                    f"before the complete run at {iso(last_complete_at)}")
        if state == "regressed":
            want(any(t.get("to") == "regressed" and t.get("reopen")
                     for t in defect.get("transitions") or []),
                 f"state: {where} is regressed without a reopening transition")
        if state == "accepted":
            want(any(t.get("to") == "accepted" and (t.get("why") or "").strip()
                     for t in defect.get("transitions") or []),
                 f"state: {where} is accepted without a why")
        if state == "verified":
            want(any(t.get("to") == "verified" for t in defect.get("transitions") or []),
                 f"state: {where} is verified without a verifying transition")

        carded_with = {t.get("card") for t in defect.get("transitions") or []
                       if t.get("to") == "carded"}
        carded_with.discard(None)
        if state == "regressed" and carded_with:
            want(defect.get("card") in carded_with,
                 f"card: {where} regressed on card {defect.get('card')!r}, "
                 f"but was carded with {sorted(carded_with)}")

        for transition in defect.get("transitions") or []:
            to = transition.get("to")
            by = transition.get("by")
            want(transition.get("from") in STATES, f"state: {where} transition from {transition.get('from')!r}")
            want(to in STATES, f"state: {where} transition to {to!r}")
            want(parse_ts(transition.get("at")) is not None,
                 f"state: {where} transition lacks a parsable at")
            want(isinstance(transition.get("reopen"), bool),
                 f"state: {where} transition reopen is not a bool")
            want(by in OWNERS, f"owner: {where} transition to {to!r} carries by {by!r}")
            want(TRANSITION_OWNER.get(to) == by,
                 f"owner: {where} transition to {to!r} carries by {by!r}, "
                 f"want {TRANSITION_OWNER.get(to)!r}")
            if to == "fixed":
                fix = defect.get("fix") or {}
                want(bool(fix.get("commit")),
                     f"owner: {where} was fixed with no fix.commit")
            if to in ("verified", "orphaned"):
                run_id = transition.get("run_id")
                row = complete_runs.get(run_id)
                want(row is not None,
                     f"verifying-run: {where} transition to {to} names run "
                     f"{run_id!r}, not a complete corpus run in yields")
            if to == "regressed":
                want(transition.get("reopen") is True,
                     f"state: {where} regressed without reopen: true")

        for row_id in corpus_by_id:
            if re.search(rf"\b{re.escape(row_id)}\b", key):
                errors.append(f"identity: {where} names corpus id {row_id}")
        for row in corpus_by_id.values():
            question = " ".join((row.get("quote") or row.get("title") or "").split())
            if question and question in key:
                errors.append(f"identity: {where} contains question text")

    # retired: never deleted, never silently a second row.
    retired = document.get("retired") or []
    want(isinstance(retired, list), "retired: is not a list")
    retired_keys: set[str] = set()
    for entry in retired:
        key = str(entry.get("defect_key") or "")
        where = f"retired {key!r}"
        want(bool(key), "retired: an entry has no defect_key")
        want(key not in retired_keys, f"retired: {where} is duplicated")
        retired_keys.add(key)
        want(key not in by_key, f"retired: {where} still has a defect row")
        want(bool((entry.get("why") or "").strip()), f"retired: {where} has no why")
        want(bool(entry.get("superseded_by") or entry.get("card")),
             f"retired: {where} names neither superseded_by nor card")
        want(entry.get("by") == "operator", f"retired: {where} was not retired by a person")
        want(parse_ts(entry.get("at")) is not None, f"retired: {where} has no parsable at")

    # append-only: the birth list plus the per-run new keys must reconstruct
    # every row, exactly once.
    carried = document.get("carried_in") or []
    want(isinstance(carried, list), "append-only: carried_in is not a list")
    seen_births: dict[str, int] = {}
    for key in carried:
        seen_births[key] = seen_births.get(key, 0) + 1
    for row in history:
        if row.get("legacy"):
            continue
        for key in row.get("new_keys") or []:
            seen_births[key] = seen_births.get(key, 0) + 1
    for key, count in sorted(seen_births.items()):
        want(count == 1, f"append-only: {key} is born {count} times")
        want(key in by_key or key in retired_keys,
             f"append-only: {key} is in carried_in or new_keys but has no row")
    for key in by_key:
        want(key in seen_births,
             f"append-only: {key} has a row but appears in neither carried_in nor any new_keys")
    for key in retired_keys:
        want(key in seen_births,
             f"append-only: retired {key} appears in neither carried_in nor any new_keys")
    for key in carried:
        want(key not in {k for row in history if not row.get("legacy")
                         for k in (row.get("new_keys") or [])},
             f"append-only: {key} is both carried in and new in a run")

    # cadence: the last complete run plus the interval, or null before the first.
    cadence = document.get("cadence")
    want(cadence in CADENCE, f"cadence: {cadence!r} is not one of {sorted(CADENCE)}")
    want(parse_ts(document.get("cadence_since")) is not None,
         "cadence: cadence_since does not parse")
    next_due = document.get("next_due")
    last_run = last_complete_yield(document)
    if next_due is None:
        want(last_run is None,
             f"cadence: next_due is null but {last_run.get('run_id') if last_run else ''} "
             "is a complete run")
    else:
        want(parse_ts(next_due) is not None, f"cadence: next_due {next_due!r} does not parse")
        if last_run is None:
            errors.append("cadence: next_due is set but no complete run exists")
        elif cadence in CADENCE:
            expected = add_interval(str(last_run.get("run_at") or ""), cadence)
            want(next_due == expected,
                 f"cadence: next_due {zulu(next_due)} != {zulu(expected)} "
                 f"({last_run.get('run_id')} + {cadence})")

    for item in results:
        for defect_key in item.get("defect_keys") or []:
            want(defect_key in by_key,
                 f"identity: result {item.get('id')!r} names missing defect {defect_key!r}")

    # the human view is generated, so a hand edit inside the markers is a lie
    if readme_path is not None:
        text = readme_path.read_text(encoding="utf-8") if readme_path.is_file() else ""
        found = view_slice(text)
        want(found is not None, "view: README.md has no ledger:view markers")
        if found is not None:
            want(found == view_block(document),
                 "view: README.md between the markers disagrees with the ledger; "
                 "run --report")

    return errors


def verify(path: Path, corpus: Path, quiet: bool = False,
           readme: Path | None = None) -> int:
    """Assert the ledger's shape, its arithmetic and its identity invariants."""

    def say(message: str, stream=sys.stdout) -> None:
        if not quiet:
            print(message, file=stream)

    if not path.is_file():
        say(f"FAIL ledger: {path} does not exist", sys.stderr)
        return 2
    try:
        document = read_ledger(path)
    except ValueError as exc:
        say(f"FAIL ledger: not JSON ({exc})", sys.stderr)
        return 2
    try:
        errors = ledger_errors(document, corpus,
                               readme if readme is not None else path.parent / "README.md")
    except (ValueError, OSError) as exc:
        say(f"FAIL ledger: cannot read the corpus ({exc})", sys.stderr)
        return 2

    if errors:
        say(f"FAIL ledger: {len(errors)} problem(s)", sys.stderr)
        for error in errors:
            say(f"  {error}", sys.stderr)
        return 1
    defects = document.get("defects") or []
    results = document.get("results") or []
    outcomes = document.get("outcomes") or {}
    sightings = sum(len(defect["sightings"]) for defect in defects)
    say(f"PASS ledger: {len(results)} probes, "
        f"{outcomes.get('answered', 0)}/{len(results)} answered "
        f"(answer rate {document.get('answer_rate', 0):.3f}), "
        f"{len(defects)} defect(s), {sightings} sighting(s), "
        f"next due {zulu(document.get('next_due'))}")
    return 0


# --- the human view --------------------------------------------------------

def _rate(value) -> str:
    try:
        return f"{float(value):.1%}"
    except (TypeError, ValueError):
        return "\u2014"


def view_body(document: dict) -> str:
    """The generated half of README.md: last run, open rows, next due.

    A pure function of the document, so two runs produce the same bytes and the
    gate can compare the rendering rather than reparse a hand-edited table.
    """
    last = (document.get("yields") or [{}])[-1]
    outcomes = last.get("outcomes") or {}
    lines = [
        "_Generated by `--report` from `ledger.json`; edit outside these "
        "markers._",
        "",
        f"Last run `{last.get('run_id') or '—'}` at "
        f"{last.get('run_at') or '—'} "
        f"({last.get('tier') or '—'}, "
        f"{'complete' if last.get('complete') else 'incomplete'})",
        "",
        "| probes | answered | refused | searched | crashed | answer rate | pass rate |",
        "|---:|---:|---:|---:|---:|---:|---:|",
        f"| {last.get('probes', '—')} | {outcomes.get('answered', 0)} | "
        f"{outcomes.get('refused', 0)} | {outcomes.get('searched', 0)} | "
        f"{outcomes.get('crashed', 0)} | {_rate(last.get('answer_rate'))} | "
        f"{_rate(last.get('pass_rate'))} |",
        "",
    ]
    states: dict[str, int] = {}
    for defect in document.get("defects") or []:
        state = str(defect.get("state"))
        states[state] = states.get(state, 0) + 1
    open_rows = sorted(
        (defect for defect in document.get("defects") or []
         if defect.get("state") in ("new", "carded", "fixed", "regressed")),
        key=lambda defect: str(defect.get("defect_key")))
    open_count = len(open_rows)
    lines.append(
        f"Open rows: {open_count} "
        f"({', '.join(f'{name} {states.get(name, 0)}' for name in ('new', 'carded', 'fixed', 'regressed'))}). "
        f"Closed: {states.get('verified', 0)} verified, "
        f"{states.get('accepted', 0)} accepted, "
        f"{states.get('orphaned', 0)} orphaned.")
    lines.append("")
    cadence = document.get("cadence")
    step = CADENCE.get(cadence)
    interval = (f"{int(step.total_seconds() // 60)} minutes" if step
                and step < timedelta(hours=1) else
                f"{int(step.total_seconds() // 3600)} hours" if step
                and step < timedelta(days=1) else
                f"{int(step.total_seconds() // 86400)} days" if step else "—")
    lines.append(f"Next due {document.get('next_due') or '—'} "
                 f"({cadence or '—'}, {interval} after the last complete run).")
    lines.append("")
    if open_rows:
        lines.append("| defect | state | since | card |")
        lines.append("|---|---|---|---|")
        for defect in open_rows:
            lines.append(f"| `{defect.get('defect_key')}` | {defect.get('state')} | "
                         f"{defect.get('since') or '—'} | {defect.get('card') or '—'} |")
    else:
        lines.append("No open rows.")
    return "\n".join(lines)


def view_block(document: dict) -> str:
    return f"{VIEW_MARKER}\n{view_body(document)}\n{VIEW_MARKER}\n"


def view_slice(text: str) -> str | None:
    """The bytes between the two markers, markers included; None if absent."""
    first = text.find(VIEW_MARKER)
    if first < 0:
        return None
    second = text.find(VIEW_MARKER, first + len(VIEW_MARKER))
    if second < 0:
        return None
    end = second + len(VIEW_MARKER)
    if text[end:end + 1] == "\n":
        end += 1
    return text[first:end]


def report(path: Path, readme: Path, document: dict) -> int:
    """Rewrite the generated half of README.md; the prose around it is a person's."""
    block = view_block(document)
    text = readme.read_text(encoding="utf-8") if readme.is_file() else (
        "# The torture probe\n\n" + VIEW_MARKER + "\n" + VIEW_MARKER + "\n")
    first = text.find(VIEW_MARKER)
    if first < 0:
        print(f"REFUSED: {readme} has no {VIEW_MARKER} marker to write between",
              file=sys.stderr)
        return 2
    current = view_slice(text) or ""
    if current == block:
        print(f"unchanged: {readme}")
        return 0
    updated = text.replace(current, block, 1)
    readme.write_text(updated, encoding="utf-8")
    print(f"wrote: {readme} from yields[-1] and the open rows")
    return 0


# --- the operator's tools --------------------------------------------------

def explain(document: dict, key: str) -> str | None:
    """The witness lines a card body needs; None when the key has no row."""
    defect = next((row for row in document.get("defects") or []
                   if row.get("defect_key") == key), None)
    if defect is None:
        return None
    results = {str(item.get("probe_key") or ""): item
               for item in document.get("results") or []}
    live = sorted({str(s.get("probe_key")) for s in defect.get("sightings") or []})
    lines = [
        f"key:        {key}",
        f"state:      {defect.get('state')} (since {defect.get('since')})",
        f"tier:       {defect.get('tier')}",
        f"card:       {defect.get('card') or '—'}",
        f"first seen: {defect.get('first_seen')}   last seen: {defect.get('last_seen')}",
        f"sightings:  {len(defect.get('sightings') or [])} "
        f"({', '.join(live) or '—'})",
    ]
    fix = defect.get("fix")
    if isinstance(fix, dict):
        lines.append(f"fix:        {fix.get('commit')} at {fix.get('at')}")
    for probe in live:
        item = results.get(probe) or {}
        oracle = item.get("oracle")
        source = (oracle or {}).get("source") if isinstance(oracle, dict) else None
        got = item.get("got")
        detail = got.get("detail") if isinstance(got, dict) else item.get("detail")
        lines.extend([
            "",
            f"probe {probe}  family={item.get('family') or '—'}  "
            f"intent={item.get('intent') or '—'}",
            f"  question: {item.get('question') or '—'}",
            f"  expected: {item.get('expected')!r}",
            f"  oracle:   {oracle!r}  source: {source or '—'}",
            f"  got:      {item.get('outcome') or '—'} — {detail or '—'}",
        ])
    lines.extend([
        "",
        "close:  python3 testing/torture_probe.py --state "
        f"'{key}=carded' --card <card-id>",
        "        python3 testing/torture_probe.py --state "
        f"'{key}=fixed' --commit <sha>",
        "        python3 testing/torture_probe.py --report",
        "reopen: a sighting reopens the same card; do not file a second one",
    ])
    return "\n".join(lines)


def card_body(document: dict, key: str) -> str | None:
    """A ready-to-paste card body; this files nothing."""
    defect = next((row for row in document.get("defects") or []
                   if row.get("defect_key") == key), None)
    if defect is None:
        return None
    results = {str(item.get("probe_key")): item
               for item in document.get("results") or []}
    live = sorted({str(s.get("probe_key")) for s in defect.get("sightings") or []})
    witnesses = []
    for probe in live:
        item = results.get(probe) or {}
        got = item.get("got") if isinstance(item.get("got"), dict) else {}
        detail = str(got.get("detail") or "—")[:160]
        witnesses.append(
            f"| `{probe}` | {item.get('question') or '—'} | "
            f"{item.get('intent') or '—'} | {item.get('expected')!r} | "
            f"{item.get('oracle')!r} | {item.get('outcome') or '—'}: {detail} |")
    lines = [
        f"**Finding** `{key}`",
        "",
        f"State `{defect.get('state')}` since {defect.get('since')}; "
        f"tier `{defect.get('tier')}`; card "
        f"{defect.get('card') or 'none yet'}.",
        "",
        "**Witnesses** (probe, question, intent, expected, oracle, got)",
        "",
        "| probe | question | intent | expected | oracle | got |",
        "|---|---|---|---|---|---|",
        *witnesses,
        "",
        f"**Close.** Record the fix with `--state '{key}=fixed' --commit <sha>`, "
        "then run the corpus against the beta that serves it (`--force`). The "
        "row moves to `verified` only when a complete corpus run passes every "
        "live probe above.",
        "",
        "**Reopen.** A later sighting reopens this same card; a second card for "
        "the same key is a second fix for one defect.",
    ]
    return "\n".join(lines)


def apply_state(path: Path, document: dict, assignment: str, *,
                card: str | None = None, commit: str | None = None,
                run_id: str | None = None, why: str | None = None,
                at: str | None = None) -> tuple[int, str]:
    """Write one operator or fix transition, with the owner the gate checks."""
    key, _, target = assignment.partition("=")
    key, target = key.strip(), target.strip()
    defect = next((row for row in document.get("defects") or []
                   if row.get("defect_key") == key), None)
    if defect is None:
        return 2, f"unknown defect key: {key}"
    if target not in STATES:
        return 2, f"unknown state {target!r}; one of {', '.join(STATES)}"
    if target in ("regressed", "orphaned"):
        want = TRANSITION_OWNER[target]
        return 2, (f"{target} is a {want}'s move, not an operator's: "
                   "a run writes it when it sights the defect or its corpus "
                   "probes are gone")
    at = at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    state = defect.get("state")

    if target == "carded":
        if not card:
            return 2, "carded needs --card <id>"
        if state != "new":
            return 2, (f"only a new row is carded (it is {state}); a regression "
                       "reopens the card it already names")
        defect["card"] = card
        _transition(defect, at, "carded",
                    why or "a person opened a card for this finding",
                    by="operator")
    elif target == "new":
        if state != "carded":
            return 2, f"only a carded row can be withdrawn (it is {state})"
        defect["card"] = None
        _transition(defect, at, "new", why or "the card was withdrawn without a fix",
                    by="operator")
    elif target == "fixed":
        if not commit:
            return 2, "fixed needs --commit <sha>"
        if state != "carded":
            return 2, (f"only a carded row is fixed (it is {state}); a regressed "
                       "row verifies on the next complete run")
        defect["fix"] = {"commit": commit, "at": at}
        _transition(defect, at, "fixed",
                    why or f"the fix landed as {commit[:12]}", by="fix")
    elif target == "verified":
        if not run_id:
            return 2, "verified needs --run <run_id> naming the complete run"
        row = next((row for row in document.get("yields") or []
                    if row.get("run_id") == run_id), None)
        if row is None or row.get("complete") is not True or row.get("tier") != "corpus":
            return 2, (f"run {run_id!r} is not a complete corpus-tier run in "
                       "yields; a run earns verified, a person does not")
        if state not in ("fixed", "regressed"):
            return 2, f"only a fixed or regressed row can be verified (it is {state})"
        _transition(defect, at, "verified",
                    why or f"complete run {run_id} passed every live probe",
                    by="run", run_id=run_id)
    elif target == "accepted":
        if not (why or "").strip():
            return 2, "accepted needs --why (a deliberate refusal needs its reason)"
        if state == "accepted":
            return 2, "that row is already accepted"
        _transition(defect, at, "accepted", why or "", by="operator")
    else:
        return 2, f"{target} is a run's move; run the corpus"

    defect["state"] = target
    write_ledger(path, document)
    return 0, f"{key}: {state} -> {target} at {at}"


# --- migration -------------------------------------------------------------

def migrate_document(document: dict, corpus_path: Path) -> dict:
    """Schema 2 -> schema 3, from what the old ledger recorded.

    Three rules the contract sets: old `yields` rows stay as they are and get
    `legacy: true` (their per-family numbers were never recorded, so inventing
    them would manufacture a trend); `carried_in` is seeded once with the keys
    that already exist, so a later run cannot claim them as new; and nothing is
    re-derived from the old `detail`, which was cut mid-sentence.

    The one projection allowed is the last run's own `yields` row: it is built
    from that run's recorded `results` (family, outcome, verdict), not from the
    old summary, so the header and the last row agree. Refused results become
    `verdict: null` because a refusal answered nothing and there is nothing to
    judge — the schema-2 value meant "refused" for 58 of 63 rows.
    """
    if document.get("schema") == SCHEMA:
        return document
    if document.get("schema") != LEGACY_SCHEMA:
        raise ValueError(f"cannot migrate schema {document.get('schema')!r}; "
                         f"only {LEGACY_SCHEMA} has a rule")

    results = []
    for item in document.get("results") or []:
        row = dict(item)
        outcome = row.get("outcome")
        old = row.get("verdict")
        if outcome == "answered":
            row["verdict"] = ("right" if old == "right-kind" else
                              "wrong" if old == "wrong-kind" else
                              old if old in VERDICTS else "unscored")
            row["verdict_detail"] = old if old in ("right-kind", "wrong-kind") else None
        else:
            row["verdict"] = None
            row["verdict_detail"] = None
        row.setdefault("expected", None)
        row.setdefault("oracle", None)
        row.setdefault("got", {"route": row.get("route"), "detail": row.get("detail")})
        results.append(row)

    outcomes, verdicts = tallies(results)
    answer_rate, pass_rate = rates(results, outcomes, verdicts)
    rows = load_corpus(corpus_path) if corpus_path.is_file() else []
    complete = bool(rows and len(results) == len(rows)
                    and all(int(item.get("status") or 0) != 0 for item in results))

    defects = []
    for item in document.get("defects") or []:
        row = dict(item)
        row.setdefault("tier", "corpus")
        row.setdefault("fix", None)
        row.setdefault("card", None)
        transitions = []
        for old in row.get("transitions") or []:
            moved = dict(old)
            moved.setdefault("by", TRANSITION_OWNER.get(moved.get("to"), "run"))
            moved.setdefault("run_id", None)
            if "why" not in moved:
                moved["why"] = moved.pop("reason", "")
            moved.pop("reason", None)
            transitions.append(moved)
        row["transitions"] = transitions
        row.setdefault("since", (transitions[-1].get("at") if transitions
                                 else row.get("first_seen")))
        defects.append(row)

    old_yields = list(document.get("yields") or [])
    document = dict(document)
    document["schema"] = SCHEMA
    document["corpus"] = corpus_record(corpus_path)
    document["tier"] = document.get("tier") or "corpus"
    document["complete"] = complete
    document["verdicts"] = verdicts
    document["answer_rate"] = answer_rate
    document["pass_rate"] = pass_rate
    document["cadence"] = document.get("cadence") or "burst"
    starts = [str(row["run_at"]) for row in old_yields if row.get("run_at")]
    document["cadence_since"] = min(starts, default=document.get("run_at"))
    document["carried_in"] = sorted({str(row.get("defect_key")) for row in defects}
                                    | {str(entry.get("defect_key"))
                                       for entry in document.get("retired") or []})
    document["retired"] = list(document.get("retired") or [])
    document["results"] = results
    document["defects"] = defects
    document.pop("reachable", None)

    header = {name: document.get(name) for name in
              ("run_at", "run_id", "tier", "complete", "probes", "outcomes",
               "verdicts", "answer_rate", "pass_rate")}
    row = yield_row({**document, **header, "results": results},
                    new_keys=[], changes={})
    # Every row the old file wrote is history and stays byte-identical as a
    # `legacy` row; the current run gets its own schema-3 projection on top, so
    # the header and `yields[-1]` agree without rewriting a thing. Two rows
    # carrying the same run_at is the point: one is the schema-2 summary, the
    # other is the record this schema can read.
    history: list[dict] = []
    for old in old_yields:
        kept = dict(old)
        kept["legacy"] = True
        history.append(kept)
    history.append(row)
    document["yields"] = history
    document["next_due"] = (add_interval(document["run_at"], document["cadence"])
                            if complete else None)
    return document


def migrate(path: Path, corpus: Path, readme: Path | None = None) -> int:
    document = read_ledger(path)
    if not document:
        print(f"REFUSED: {path} does not exist", file=sys.stderr)
        return 2
    if document.get("schema") == SCHEMA:
        print(f"nothing to migrate: {path} is already {SCHEMA}")
        return 0
    try:
        migrated = migrate_document(document, corpus)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    write_ledger(path, migrated)
    print(f"migrated: {path} -> {SCHEMA} "
          f"(carried_in {len(migrated['carried_in'])}, "
          f"{sum(1 for row in migrated['yields'] if row.get('legacy'))} legacy "
          "yields row(s), next due " + zulu(migrated.get("next_due")) + ")")
    if readme is not None and readme.is_file():
        report(path, readme, migrated)
    return 0


# --- self-test -------------------------------------------------------------

def _result(**overrides) -> dict:
    result = {
        "id": "P1", "probe_key": "P1", "question_hash": "0" * 16,
        "status": 200, "outcome": "refused", "route": "Ask \u2014 Notthott",
        "family": "route", "intent": "route", "question": "where do i go",
        "verdict": None, "verdict_detail": None, "expected": None,
        "oracle": None, "got": {"route": "Ask \u2014 Notthott", "detail": ""},
        "expected_kind": None, "entity": None,
    }
    result.update(overrides)
    result.setdefault("defect_keys", defects_of(result))
    return result


def _fixture(corpus_path: Path) -> dict:
    """A small schema-3 ledger that passes every assertion.

    Hand-built rather than copied from the committed ledger: a canary that
    mutates real history proves the mutation, not the rule, and a real ledger
    changes under the test.
    """
    corpus = [
        {"id": "P1", "quote": "one", "family": "route", "intent": "route"},
        {"id": "P2", "quote": "two", "family": "leveling", "intent": "leveling"},
    ]
    corpus_path.write_text(json.dumps({"questions": corpus}), encoding="utf-8")
    t1 = "2026-12-05T01:00:00+00:00"
    t2 = "2026-12-05T02:00:00+00:00"
    refused = _result(
        id="P1", probe_key="P1", question="one", family="route",
        outcome="refused", verdict=None,
        got={"route": "Ask \u2014 Notthott", "detail": "Nothing here reads one"},
        defect_keys=["ask:unrouted#unreadable", "ask:leveling#slot-missing:level"])
    answered = _result(
        id="P2", probe_key="P2", question="two", family="leveling",
        outcome="answered", verdict="unscored", route="Leveling plan \u2014 Notthott",
        got={"route": "Leveling plan \u2014 Notthott", "detail": "rendered"},
        defect_keys=[])
    results = [refused, answered]
    outcomes, verdicts = tallies(results)
    answer_rate, pass_rate = rates(results, outcomes, verdicts)
    families = family_counts(results)
    yields = [{
        "run_at": t1, "run_id": "r1", "complete": True, "tier": "corpus",
        "probes": 2, "outcomes": outcomes, "verdicts": verdicts,
        "families": families, "answer_rate": answer_rate, "pass_rate": pass_rate,
        "new_classes": 0, "new_keys": [], "regressed": 0, "verified": 0,
        "orphaned": 0,
    }]
    defects = [
        {"defect_key": "ask:unrouted#unreadable", "surface": "ask",
         "subject": "unrouted", "symptom": "unreadable", "facet": "",
         "tier": "corpus", "state": "new", "first_seen": t1, "last_seen": t1,
         "since": t1, "card": None, "fix": None,
         "sightings": [{"run_id": "r1", "run_at": t1, "probe_key": "P1"}],
         "transitions": []},
        {"defect_key": "ask:leveling#slot-missing:level", "surface": "ask",
         "subject": "leveling", "symptom": "slot-missing", "facet": "level",
         "tier": "corpus", "state": "fixed", "first_seen": t1, "last_seen": t1,
         "since": t2, "card": "t_owner",
         "fix": {"commit": "abc1234", "at": t2},
         "sightings": [{"run_id": "r1", "run_at": t1, "probe_key": "P1"}],
         "transitions": [
             {"at": t1, "from": "new", "to": "carded", "by": "operator",
              "run_id": None, "reopen": False, "why": "carded", "card": "t_owner"},
             {"at": t2, "from": "carded", "to": "fixed", "by": "fix",
              "run_id": None, "reopen": False, "why": "fixed", "card": "t_owner"}]},
    ]
    return {
        "schema": SCHEMA, "corpus": corpus_record(corpus_path),
        "run_at": t1, "run_id": "r1", "tier": "corpus", "complete": True,
        "base": "http://example.invalid", "probes": 2, "outcomes": outcomes,
        "verdicts": verdicts, "answer_rate": answer_rate, "pass_rate": pass_rate,
        "cadence": "burst", "cadence_since": t1,
        "next_due": add_interval(t1, "burst"), "carried_in": sorted(
            [row["defect_key"] for row in defects]),
        "retired": [], "results": results, "defects": defects, "yields": yields,
    }


def self_test() -> int:
    """Identity, classifier and state machine, on bodies the site really returns."""
    failures: list[str] = []
    checks = 0
    canaries: list[str] = []

    def check(condition: bool, message: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            failures.append(message)

    # --- the outcome classifier (kept from the walking skeleton) ------------
    cases = [
        ("answered", 200,
         "<title>Thunderfury, Blessed Blade of the Windseeker \u2014 Notthott</title>"
         '<div role="status"><p class="notice">Showing 1 of 1</p></div>'),
        ("refused", 200,
         "<title>Ask \u2014 Notthott</title>"
         '<div role="status"><p class="notice">\u201cx\u201d fits more than one answer</p></div>'),
        ("searched", 200, "<title>Search: cruel barb \u2014 Notthott</title>"),
        ("crashed", 500, "boom"),
        ("crashed", 200, "<title>Not found \u2014 Notthott</title>"),
    ]
    for expected, status, body in cases:
        got, _ = outcome_of(status, body)
        check(got == expected, f"outcome_of({status}, {body[:24]!r}) = {got}, want {expected}")
    check(named_entity('<div role="status">x <a href="/quest/7787">q</a></div>')
          == ("quest", "7787"), "named_entity did not read /quest/7787")

    # --- case 1: two probes of one defect are one row, two sightings --------
    a = _result(id="P1", probe_key="P1", outcome="searched",
                route="Search: one \u2014 Notthott", question="one")
    b = _result(id="P2", probe_key="P2", outcome="searched",
                route="Search: two \u2014 Notthott", question="two")
    check(a["defect_keys"] == ["ask:unrouted#no-route"],
          f"searched fall-through keyed {a['defect_keys']}")
    defects, _ = fold([], [a, b], run_id="r1", run_at="2026-12-05T01:00:00+00:00",
                      corpus_ids={"P1", "P2"}, complete=True)
    check(len(defects) == 1, f"two probes of one defect made {len(defects)} rows")
    check(len(defects[0]["sightings"]) == 2,
          f"one defect holds {len(defects[0]['sightings'])} sightings, want 2")

    # --- case 2: reordering or re-punctuating the corpus moves no probe key --
    rows = [{"id": "Q1", "quote": "Where do I go?"},
            {"id": "Q2", "quote": "What next at 43?"}]
    straight = [probe_identity(row) for row in rows]
    shuffled = [probe_identity(row) for row in reversed(rows)]
    check([key for key, _ in straight] == ["Q1", "Q2"],
          f"probe keys are not corpus ids: {straight}")
    check(sorted(shuffled) == sorted(straight),
          "shuffling the corpus changed a probe key")
    repunctuated = probe_identity({"id": "Q1", "quote": "Where do I go."})
    check(repunctuated[0] == straight[0][0],
          "changing ? to . changed probe_key")
    check(repunctuated[1] != straight[0][1],
          "changing the text did not move question_hash (change detection)")
    with tempfile.TemporaryDirectory() as scratch:
        duplicate = Path(scratch) / "duplicate.json"
        duplicate.write_text(json.dumps({"questions": [{"id": "Z"}, {"id": "Z"}]}),
                             encoding="utf-8")
        try:
            load_corpus(duplicate)
        except ValueError as exc:
            check("not unique" in str(exc), f"duplicate ids refused oddly: {exc}")
        else:
            check(False, "duplicate corpus ids were not refused")

    # --- case 3: a verified defect that reappears is regressed, not refiled --
    seen = _result(id="P1", probe_key="P1", outcome="searched",
                   route="Search: one \u2014 Notthott", question="one")
    seeded, _ = fold([], [seen], run_id="r1", run_at="2026-12-05T01:00:00+00:00",
                     corpus_ids={"P1"}, complete=True)
    seeded[0]["state"] = "verified"
    seeded[0]["card"] = "t_owner"
    seeded[0]["transitions"].append({"at": "2026-12-05T01:00:00+00:00",
                                     "from": "fixed", "to": "verified",
                                     "by": "run", "run_id": "r1",
                                     "why": "seeded", "card": "t_owner",
                                     "reopen": False})
    again = _result(id="P1", probe_key="P1", outcome="searched",
                    route="Search: one \u2014 Notthott", question="one")
    defects, changes = fold(seeded, [again], run_id="r2",
                            run_at="2026-12-05T02:00:00+00:00",
                            corpus_ids={"P1"}, complete=True)
    check(len(defects) == 1, "a regressed defect was duplicated")
    check(defects[0]["state"] == "regressed",
          f"a verified defect reappeared as {defects[0]['state']}")
    check(len(defects[0]["sightings"]) == 2,
          "the regressed defect did not append a sighting")
    check(defects[0]["card"] == "t_owner", "regression lost the owning card")
    check(defects[0]["transitions"][-1]["reopen"] is True,
          "regression did not ask for the card to reopen")
    check(changes["regressed"] == 1, "regression was not counted")

    # --- case 4: one response can evidence several orthogonal defects --------
    body = ('<title>Leveling plan \u2014 Notthott</title>'
            '<div role="status" data-refusal="quest_state_required">'
            'No quest log was supplied. <a href="/item/1">x</a></div>')
    multi = _result(id="M1", probe_key="M1", outcome="answered", route="",
                    verdict="wrong", expected_kind="quest", entity="/item/1",
                    question="q")
    multi["defect_keys"] = defects_of(multi, body)
    check(multi["defect_keys"] == ["answer:leveling#reason:quest-state-required",
                                   "answer:leveling#wrong-kind:item"],
          f"orthogonal checks produced {multi['defect_keys']}")

    # --- case 5: verified is earned by a complete run, never by absence ------
    failing = _result(id="P1", probe_key="P1", outcome="searched",
                      route="Search: one \u2014 Notthott", question="one")
    fixed, _ = fold([], [failing], run_id="r1", run_at="2026-12-05T01:00:00+00:00",
                    corpus_ids={"P1"}, complete=True)
    fixed[0]["state"] = "fixed"
    fixed[0]["card"] = "t_owner"
    passing = _result(id="P1", probe_key="P1", outcome="answered",
                      route="Leveling plan \u2014 Notthott", verdict="unscored")
    passing["defect_keys"] = []
    held, _ = fold(fixed, [passing], run_id="r2", run_at="2026-12-05T02:00:00+00:00",
                   corpus_ids={"P1"}, complete=False)
    check(held[0]["state"] == "fixed",
          f"an incomplete run verified a defect ({held[0]['state']})")
    probed, _ = fold(fixed, [passing], run_id="r3", run_at="2026-12-05T03:00:00+00:00",
                     corpus_ids={"P1"}, complete=True, tier="probe")
    check(probed[0]["state"] == "fixed",
          "a probe-tier run verified a defect; only a corpus run may")
    earned, _ = fold(fixed, [passing], run_id="r4", run_at="2026-12-05T04:00:00+00:00",
                     corpus_ids={"P1"}, complete=True)
    check(earned[0]["state"] == "verified",
          f"a complete passing run left the defect {earned[0]['state']}")
    orphaned, _ = fold(fixed, [], run_id="r5", run_at="2026-12-05T05:00:00+00:00",
                       corpus_ids={"P9"}, complete=True)
    check(orphaned[0]["state"] == "orphaned",
          f"a defect with no live probe is {orphaned[0]['state']}")

    # --- case 6: a timeout is infrastructure, not a defect -------------------
    timeout = _result(id="P1", probe_key="P1", status=0, outcome="skipped",
                      route="", question="q")
    timeout["defect_keys"] = defects_of(timeout)
    check(timeout["defect_keys"] == [], f"a timeout filed {timeout['defect_keys']}")

    # --- case 7: the classifier's facets, from real refusal prose ------------
    slot_body = ('<title>Ask \u2014 Notthott</title><p class="notice">'
                 'That reads as leveling chain, &quot;what next at 43&quot;, but it '
                 'needs Level. Nothing was filled in to get past it.</p>')
    check(refusal_key(slot_body) == "ask:leveling#slot-missing:level",
          f"slot-missing keyed {refusal_key(slot_body)}")
    menu_body = ('<title>Ask \u2014 Notthott</title><p class="notice">'
                 'Nothing here reads \u201cwhere do i go\u201d as a question this '
                 'site answers.</p>')
    check(refusal_key(menu_body) == "ask:unrouted#unreadable",
          f"unreadable keyed {refusal_key(menu_body)}")
    crash = _result(id="P1", probe_key="P1", status=503, outcome="crashed",
                    route="", question="q")
    crash["defect_keys"] = defects_of(crash)
    check(crash["defect_keys"] == ["http:5xx:unknown"],
          f"a 503 keyed {crash['defect_keys']}")
    check(_route_slug("Search: where do i go \u2014 Notthott") == "search",
          "a search title leaked its query into the route facet")
    reflected = _result(id="P1", probe_key="P1", status=500, outcome="crashed",
                        route="where do i go \u2014 Notthott",
                        question="where do i go")
    reflected["defect_keys"] = defects_of(reflected)
    check(reflected["defect_keys"] == ["http:5xx:unknown"],
          f"an unknown title leaked the question: {reflected['defect_keys']}")

    # --- case 8: --verify bites on a blinded ledger, once per named reason ---
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        corpus_path = scratch / "corpus.json"
        readme_path = scratch / "README.md"
        ledger_path = scratch / "ledger.json"
        base = _fixture(corpus_path)
        readme_path.write_text("# Torture\n\n" + view_block(base) + "\n", encoding="utf-8")

        def blind(mutator, *, keep_view: bool = True) -> list[str]:
            copy_doc = copy.deepcopy(base)
            mutator(copy_doc)
            if keep_view:
                readme_path.write_text("# Torture\n\n" + view_block(copy_doc) + "\n",
                                       encoding="utf-8")
            ledger_path.write_text(json.dumps(copy_doc), encoding="utf-8")
            return ledger_errors(copy_doc, corpus_path, readme_path)

        def canary(name: str, mutator, *, only: bool = True) -> None:
            """Fail the way `--verify` fails: exit 1, and this reason named.

            The harness writes a temp copy and calls the same `verify()` the
            gate does, so a green here is the gate's own code path, not a
            second reader of the same rules.
            """
            found = blind(mutator)
            code = verify(ledger_path, corpus_path, quiet=True, readme=readme_path)
            hit = [message for message in found if message.startswith(name + ":")]
            if code != 1:
                failures.append(f"canary {name}: --verify exited {code}, want 1")
            elif not hit:
                failures.append(f"canary {name}: planted defect not named, got {found}")
            elif only and len(found) != 1:
                failures.append(f"canary {name}: expected one failure, got {found}")
            else:
                canaries.append(name)

        clean = blind(lambda doc: None)
        check(not clean, f"the fixture does not pass its own gate: {clean}")
        check(verify(ledger_path, corpus_path, quiet=True, readme=readme_path) == 0,
              "the temp copy does not pass --verify")

        def drop_row(doc):
            doc["defects"] = [row for row in doc["defects"]
                              if row["defect_key"] != "ask:unrouted#unreadable"]
            doc["results"][0]["defect_keys"] = []
        canary("append-only", drop_row, only=False)

        def stale_fix(doc):
            doc["defects"][1]["since"] = "2026-12-05T00:00:00+00:00"
        canary("stale-fix", stale_fix)

        def strip_card(doc):
            doc["defects"][1]["state"] = "carded"
            doc["defects"][1]["card"] = None
            doc["defects"][1]["fix"] = None
            doc["defects"][1]["transitions"] = doc["defects"][1]["transitions"][:1]
            doc["defects"][1]["since"] = "2026-12-05T01:00:00+00:00"
        canary("card", strip_card)

        def ghost_run(doc):
            doc["defects"][1]["state"] = "verified"
            doc["defects"][1]["transitions"].append(
                {"at": "2026-12-05T03:00:00+00:00", "from": "fixed",
                 "to": "verified", "by": "run", "run_id": "ghost",
                 "reopen": False, "why": "a run that is not in yields",
                 "card": "t_owner"})
        canary("verifying-run", ghost_run)

        def operator_verified(doc):
            doc["defects"][1]["state"] = "verified"
            doc["defects"][1]["transitions"].append(
                {"at": "2026-12-05T03:00:00+00:00", "from": "fixed",
                 "to": "verified", "by": "operator", "run_id": "r1",
                 "reopen": False, "why": "a person says so", "card": "t_owner"})
        canary("owner", operator_verified)

        def bad_cadence(doc):
            doc["next_due"] = "2026-12-05T03:00:00+00:00"
        canary("cadence", bad_cadence)

        check(due_message(base, parse_ts("2026-12-05T01:14:00+00:00")).startswith("not due"),
              "a tick a minute before next_due read as due")
        check(due_message(base, parse_ts("2026-12-05T01:16:00+00:00")).startswith("due"),
              "a tick past next_due did not read as due")

        check(explain(base, "ask:nope#missing") is None,
              "--explain found a key that has no row")
        if explain(base, "ask:nope#missing") is None:
            canaries.append("--explain unknown key")
        check(card_body(base, "ask:nope#missing") is None,
              "--card built a body for a key that has no row")

        # The view is generated, so a hand edit is refused and a rerun is stable.
        hand = view_block(base).replace("| 2 |", "| 3 |")
        readme_path.write_text("# Torture\n\n" + hand + "\n", encoding="utf-8")
        check(any(message.startswith("view:")
                  for message in ledger_errors(base, corpus_path, readme_path)),
              "--verify passed a hand-edited README")
        readme_path.write_text("# Torture\n\n" + view_block(base) + "\n", encoding="utf-8")
        report(ledger_path, readme_path, base)
        first = readme_path.read_text(encoding="utf-8")
        report(ledger_path, readme_path, base)
        check(readme_path.read_text(encoding="utf-8") == first,
              "--report is not byte-stable across two runs")

        # Migration: the old rows survive, the birth list is seeded, and a
        # refusal's verdict becomes null rather than "unscored".
        legacy = {
            "schema": LEGACY_SCHEMA, "run_at": "2026-12-05T01:00:00+00:00",
            "run_id": "r1", "base": "http://example.invalid",
            "corpus": "corpus.json", "probes": 2,
            "outcomes": {"refused": 1, "answered": 1},
            "verdicts": {"unscored": 2}, "pass_rate": 0.5, "cadence": "burst",
            "reachable": True,
            "results": [
                {"id": "P1", "probe_key": "P1", "question_hash": "0" * 16,
                 "status": 200, "outcome": "refused", "verdict": "unscored",
                 "defect_keys": ["ask:unrouted#unreadable"], "route": "Ask",
                 "family": "route"},
                {"id": "P2", "probe_key": "P2", "question_hash": "0" * 16,
                 "status": 200, "outcome": "answered", "verdict": "unscored",
                 "defect_keys": [], "route": "Leveling", "family": "leveling"}],
            "defects": [{"defect_key": "ask:unrouted#unreadable",
                         "surface": "ask", "subject": "unrouted",
                         "symptom": "unreadable", "facet": "", "state": "new",
                         "first_seen": "2026-12-05T01:00:00+00:00",
                         "last_seen": "2026-12-05T01:00:00+00:00",
                         "sightings": [{"run_id": "r1",
                                        "run_at": "2026-12-05T01:00:00+00:00",
                                        "probe_key": "P1"}],
                         "card": None,
                         "transitions": [{"at": "2026-12-05T01:00:00+00:00",
                                          "from": "new", "to": "accepted",
                                          "reason": "deliberate",
                                          "reopen": False}]}],
            "yields": [{"run_at": "2026-12-04T01:00:00+00:00", "probes": 12,
                        "answered": 0, "pass_rate": 0.0, "new_classes": 0},
                       {"run_at": "2026-12-05T01:00:00+00:00", "probes": 2,
                        "answered": 1, "pass_rate": 0.5, "new_classes": 1}],
        }
        migrated = migrate_document(copy.deepcopy(legacy), corpus_path)
        check(migrated["schema"] == SCHEMA, "migration left the schema alone")
        check(migrated["carried_in"] == ["ask:unrouted#unreadable"],
              f"migration seeded carried_in as {migrated['carried_in']}")
        check(migrated["yields"][0].get("legacy") is True,
              "migration did not mark the older yields row legacy")
        check(migrated["yields"][-1]["run_id"] == "r1"
              and not migrated["yields"][-1].get("legacy"),
              "migration did not project the current run's own yields row")
        check(migrated["results"][0]["verdict"] is None,
              "migration left a refusal scored")
        check(migrated["results"][1]["verdict"] == "unscored",
              "migration dropped the answered probe's verdict")
        check(migrated["defects"][0]["transitions"][0]["by"] == "operator",
              "migration did not backfill the transition owner")
        check(migrated["next_due"] == add_interval("2026-12-05T01:00:00+00:00", "burst"),
              f"migration set next_due {migrated['next_due']}")
        check(not ledger_errors(migrated, corpus_path, None),
              f"the migrated fixture fails its own gate: "
              f"{ledger_errors(migrated, corpus_path, None)}")

    if failures:
        print(f"FAIL self-test: {len(failures)} check(s)")
        for failure in failures:
            print(f"  {failure}")
        return 1
    for name in canaries:
        print(f"PASS canary: {name}")
    print(f"PASS self-test: {checks} check(s), {len(canaries)} canary(s)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://127.0.0.1:8765",
                        help="the deployed site to ask (default the local dev server)")
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--out", type=Path, default=LEDGER)
    parser.add_argument("--readme", type=Path, default=README)
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--limit", type=int, default=0, help="ask only the first N probes")
    parser.add_argument("--tier", choices=TIERS, default="corpus",
                        help="a probe-tier run may sight and regress, never verify")
    parser.add_argument("--force", action="store_true",
                        help="run even when next_due is in the future (a fix card)")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--verify", action="store_true",
                        help="assert the ledger's shape, arithmetic and keys")
    parser.add_argument("--migrate", action="store_true",
                        help="schema 2 -> schema 3 from recorded data, no network")
    parser.add_argument("--explain", metavar="DEFECT_KEY")
    parser.add_argument("--card", metavar="DEFECT_KEY|ID",
                        help="the card body for a key, or the card id beside --state")
    parser.add_argument("--state", metavar="DEFECT_KEY=STATE")
    parser.add_argument("--card-id", dest="card_id", metavar="ID",
                        help="the card a `carded` row points at")
    parser.add_argument("--commit", metavar="SHA", help="the fix a `fixed` row records")
    parser.add_argument("--run", dest="run_id", metavar="RUN_ID",
                        help="the complete run that earns a `verified` row")
    parser.add_argument("--why", metavar="TEXT", help="why a row is accepted")
    parser.add_argument("--report", action="store_true",
                        help="rewrite README.md between the ledger:view markers")
    parser.add_argument("--due", action="store_true",
                        help="is a run due? informational, exit 0 either way")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.verify:
        return verify(args.out, args.corpus, readme=args.readme)
    if args.migrate:
        return migrate(args.out, args.corpus, args.readme)

    document = read_ledger(args.out)
    if args.due:
        if not document:
            print(f"FAIL due: {args.out} does not exist", file=sys.stderr)
            return 2
        try:
            print(due_message(document))
        except (TypeError, ValueError) as exc:
            print(f"FAIL due: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.explain:
        text = explain(document, args.explain)
        if text is None:
            print(f"unknown defect key: {args.explain}", file=sys.stderr)
            return 2
        print(text)
        return 0
    if args.card:
        text = card_body(document, args.card)
        if text is None:
            print(f"unknown defect key: {args.card}", file=sys.stderr)
            return 2
        print(text)
        return 0
    if args.state:
        if not document:
            print(f"FAIL state: {args.out} does not exist", file=sys.stderr)
            return 2
        code, line = apply_state(args.out, document, args.state,
                                 card=args.card_id or args.card, commit=args.commit,
                                 run_id=args.run_id, why=args.why)
        print(line, file=sys.stderr if code else sys.stdout)
        return code
    if args.report:
        if not document:
            print(f"FAIL report: {args.out} does not exist", file=sys.stderr)
            return 2
        return report(args.out, args.readme, document)
    return run(args.base, args.corpus, args.out, args.timeout, args.limit,
               tier=args.tier, force=args.force)


if __name__ == "__main__":
    raise SystemExit(main())
