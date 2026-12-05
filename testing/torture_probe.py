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
follows. What it can say today is which questions get no answer at all — and
that is already a fix list, because the site holds the data for most of them.

A finding has two identities, documented in `docs/qa/torture/IDENTITY.md`:

    probe_key      the corpus id ("A01"). Never a hash of the question: two
                   lines differing only in spacing or a trailing "?" would
                   collide, and the collision would merge two probes.
    question_hash  sha256 of the question text, for change detection only.
    defect_key     what the site did — surface, subject, symptom and facet,
                   every part observed. Never the corpus id or the question.

A probe may evidence several defects in one response (an answer page can carry
a machine refusal reason and name an entity of the wrong kind). A repeat is a
sighting on the same defect, not a new row. A defect marked `fixed` or
`verified` that is sighted again becomes `regressed` and names its card for
reopening; `verified` is earned only by a complete run that passes every live
probe the defect has.

    python3 testing/torture_probe.py --base http://10.0.1.104:8080
    python3 testing/torture_probe.py --self-test          # identity + classifier
    python3 testing/torture_probe.py --verify             # the ledger's own gate
    python3 testing/torture_probe.py --migrate --base …   # v1 rows -> v2 ledger

Exit 0 when the run completed, 1 when the site was unreachable, 2 on usage,
a refused migration, or a ledger that fails `--verify`.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
LEDGER = ROOT / "docs" / "qa" / "torture" / "ledger.json"
SCHEMA = "torture-ledger/2"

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
        if result.get("verdict") == "wrong-kind":
            entity = str(result.get("entity") or "")
            got = entity.strip("/").split("/")[0] if entity else "unknown"
            keys.append(f"answer:{route}#wrong-kind:{_slug(got)}")
    return sorted(set(keys))


def blank_defect(key: str, run_at: str) -> dict:
    """A new ledger row for one defect key."""
    fields = split_key(key)
    return {"defect_key": key, **fields, "state": "new",
            "first_seen": run_at, "last_seen": run_at, "sightings": [],
            "card": None, "transitions": []}


def _transition(defect: dict, at: str, to: str, reason: str,
                reopen: bool = False) -> None:
    defect["transitions"].append({
        "at": at, "from": defect["state"], "to": to, "reason": reason,
        "card": defect.get("card"), "reopen": reopen})


def fold(defects: list[dict], results: list[dict], *, run_id: str,
         run_at: str, corpus_ids: set[str], complete: bool
         ) -> tuple[list[dict], dict]:
    """Fold one run into the standing defects.

    Returns (defects in key order, counts). A repeat appends a sighting rather
    than a row. A sighting on `fixed`/`verified` flips to `regressed` and marks
    the card for reopening. `verified` is earned only by a *complete* run that
    passes every live probe the defect has (at least one); a defect whose
    probes all left the corpus becomes `orphaned`. A sighting dedupes on
    `(run_id, probe_key)`, so a retry cannot double-count.
    """
    by_key = {d["defect_key"]: d for d in defects}
    counts = {"new": 0, "regressed": 0, "verified": 0, "orphaned": 0}
    observed: set[str] = set()
    ran = {str(r.get("probe_key")) for r in results}

    for result in results:
        probe = str(result.get("probe_key") or "")
        for key in result.get("defect_keys") or []:
            observed.add(key)
            defect = by_key.get(key)
            if defect is None:
                defect = blank_defect(key, run_at)
                by_key[key] = defect
                counts["new"] += 1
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
                            reopen=bool(defect.get("card")))
                defect["state"] = target
                counts["regressed" if target == "regressed" else "new"] += 1
            elif defect["state"] in ("fixed", "verified"):
                _transition(defect, run_at, "regressed",
                            f"a sighting on a defect marked {defect['state']}",
                            reopen=True)
                defect["state"] = "regressed"
                counts["regressed"] += 1

    for defect in by_key.values():
        if defect["defect_key"] in observed:
            continue
        live = sorted({str(s.get("probe_key")) for s in defect["sightings"]
                       if str(s.get("probe_key")) in corpus_ids})
        if not live:
            if complete and defect["state"] not in ("accepted", "orphaned"):
                _transition(defect, run_at, "orphaned",
                            "no probe for this defect remains in the corpus")
                defect["state"] = "orphaned"
                counts["orphaned"] += 1
            continue
        if not complete or not all(probe in ran for probe in live):
            continue
        if defect["state"] in ("fixed", "regressed"):
            _transition(defect, run_at, "verified",
                        f"a complete run passed all {len(live)} live probe(s)")
            defect["state"] = "verified"
            counts["verified"] += 1
        elif defect["state"] == "orphaned" and defect.get("card"):
            _transition(defect, run_at, "verified",
                        f"a complete run passed all {len(live)} re-added probe(s)")
            defect["state"] = "verified"
            counts["verified"] += 1

    ordered = sorted(by_key.values(), key=lambda d: d["defect_key"])
    for defect in ordered:
        defect["sightings"].sort(
            key=lambda s: (s.get("run_at") or "", s.get("probe_key") or "",
                           s.get("run_id") or ""))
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
    # `answered` plus a named entity of the wrong kind is the one correctness
    # signal this skeleton can make without an oracle per question.
    verdict = "unscored"
    if outcome == "answered" and expected and entity:
        verdict = "right-kind" if entity[0] == expected else "wrong-kind"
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
        "verdict": verdict,
    }
    result["defect_keys"] = defects_of(result, body)
    return result


# --- ledger ----------------------------------------------------------------

def read_ledger(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def yields_rows(previous: dict) -> list[dict]:
    return list(previous.get("yields") or [])[-50:]


def write_ledger(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")


def run(base: str, corpus: Path, out: Path, timeout: int, limit: int,
        migrate: bool = False) -> int:
    rows = load_corpus(corpus)
    if limit:
        rows = rows[:limit]
    if not rows:
        print(f"no probes in {corpus}", file=sys.stderr)
        return 2

    previous = read_ledger(out)
    if previous and previous.get("schema") != SCHEMA and not migrate:
        print(f"REFUSED: {out} is schema {previous.get('schema') or 'v1'}; "
              "run --migrate against the same beta first", file=sys.stderr)
        return 2

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = [probe(base, row, timeout) for row in rows]
    counts: dict[str, int] = {}
    verdicts: dict[str, int] = {}
    for item in results:
        counts[item["outcome"]] = counts.get(item["outcome"], 0) + 1
        verdicts[item["verdict"]] = verdicts.get(item["verdict"], 0) + 1

    total = len(results)
    answered = counts.get("answered", 0)
    pass_rate = round(answered / total, 3) if total else 0.0
    answered_any = any(item["status"] != 0 for item in results)
    complete = bool(answered_any and limit == 0 and total == len(rows)
                    and all(item["status"] != 0 for item in results))

    if migrate:
        before = previous.get("outcomes") or {}
        if previous.get("probes") != total or before != counts:
            print("REFUSED: the beta no longer reproduces the baseline; "
                  f"before {before} / {previous.get('probes')} probes, "
                  f"now {counts} / {total} probes", file=sys.stderr)
            return 2

    run_id = hashlib.sha256(f"{started}|{base}".encode("utf-8")).hexdigest()[:PROBE_HASH_LEN]
    standing = [] if migrate else [json.loads(json.dumps(d))
                                   for d in previous.get("defects") or []]
    defects, changes = fold(standing, results, run_id=run_id, run_at=started,
                            corpus_ids={str(row.get("id")) for row in rows},
                            complete=complete)

    document = {
        "run_at": started,
        "run_id": run_id,
        "schema": SCHEMA,
        "base": base,
        "corpus": str(corpus.relative_to(ROOT)),
        "probes": total,
        "outcomes": counts,
        "verdicts": verdicts,
        "pass_rate": pass_rate,
        "cadence": "burst",
        "reachable": answered_any,
        "results": results,
        "defects": defects,
    }
    history = yields_rows(previous)
    if answered_any:
        history.append({"run_at": started, "probes": total, "answered": answered,
                        "pass_rate": pass_rate, "new_classes": changes["new"],
                        "regressed": changes["regressed"]})
    document["yields"] = history
    write_ledger(out, document)

    print(f"{total} probes against {base} at {started}")
    for name in ("answered", "refused", "searched", "crashed", "skipped"):
        if counts.get(name):
            print(f"  {name:<9} {counts[name]:>3}")
    if verdicts.get("wrong-kind"):
        print(f"  wrong-kind {verdicts['wrong-kind']:>2}")
    print(f"  answered rate {pass_rate:.0%}  ·  ledger {out}")
    if not answered_any:
        print("SKIPPED: the site did not answer; cadence left alone", file=sys.stderr)
        return 1

    print(f"\n{len(defects)} defect(s): {changes['new']} new, "
          f"{changes['regressed']} regressed, {changes['verified']} verified, "
          f"{changes['orphaned']} orphaned")
    for defect in defects:
        if not any(s.get("run_id") == run_id for s in defect["sightings"]):
            continue
        print(f"  {defect['defect_key']:<34} {defect['state']:<9} "
              f"{len(defect['sightings']):>2} sighting(s)  card {defect.get('card') or '—'}")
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
    return 0


# --- the ledger's own gate --------------------------------------------------

def verify(path: Path, corpus: Path, quiet: bool = False) -> int:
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
        return 1
    errors: list[str] = []

    def want(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    rows = load_corpus(corpus)
    corpus_by_id = {str(row.get("id")): row for row in rows}
    want(document.get("schema") == SCHEMA,
         f"schema is {document.get('schema')!r}, want {SCHEMA!r}")
    results = document.get("results") or []
    probes = document.get("probes")
    want(probes == len(results), f"probes {probes!r} != {len(results)} result rows")
    outcomes = document.get("outcomes") or {}
    want(sum(outcomes.values()) == len(results),
         f"outcome counts sum to {sum(outcomes.values())}, want {len(results)}")
    answered = outcomes.get("answered", 0)
    want(document.get("pass_rate") == round(answered / len(results), 3)
         if results else document.get("pass_rate") == 0.0,
         "pass_rate does not match outcomes")

    seen_probes: set[str] = set()
    for item in results:
        where = f"result {item.get('id')!r}"
        key = str(item.get("probe_key") or "")
        want(bool(key), f"{where} has no probe_key")
        want(key == str(item.get("id")), f"{where} probe_key {key!r} is not its id")
        want(key not in seen_probes, f"{where} repeats probe_key {key!r}")
        seen_probes.add(key)
        want(re.fullmatch(r"[0-9a-f]{16}", str(item.get("question_hash") or ""))
             is not None, f"{where} question_hash is not 16 hex")
        keys = item.get("defect_keys")
        want(isinstance(keys, list), f"{where} defect_keys is not a list")
        for defect_key in keys or []:
            try:
                split_key(defect_key)
            except ValueError as exc:
                errors.append(f"{where}: {exc}")
            for other in seen_probes:
                if re.search(rf"\b{re.escape(other)}\b", defect_key):
                    errors.append(f"{where}: defect_key names probe id {other}")
        if item.get("status") == 0 or item.get("outcome") == "skipped":
            want(not keys, f"{where} is a skip but carries a defect")

    defects = document.get("defects") or []
    want(bool(defects), "the ledger holds no defects")
    by_key: dict[str, dict] = {}
    for defect in defects:
        key = str(defect.get("defect_key") or "")
        where = f"defect {key!r}"
        try:
            fields = split_key(key)
        except ValueError as exc:
            errors.append(f"{where}: {exc}")
            continue
        want(key not in by_key, f"{where} is duplicated")
        by_key[key] = defect
        for name, value in fields.items():
            want(defect.get(name) == value,
                 f"{where} field {name} is {defect.get(name)!r}, want {value!r}")
        want(defect.get("state") in STATES,
             f"{where} state {defect.get('state')!r} is not in STATES")
        want(bool(defect.get("first_seen")), f"{where} has no first_seen")
        want(defect.get("first_seen", "") <= defect.get("last_seen", ""),
             f"{where} first_seen is after last_seen")
        sightings = defect.get("sightings") or []
        want(bool(sightings), f"{where} has no sightings")
        signatures = set()
        for sighting in sightings:
            signature = (sighting.get("run_id"), sighting.get("probe_key"))
            want(all(signature), f"{where} sighting lacks run_id/probe_key")
            want(signature not in signatures, f"{where} duplicates a sighting {signature}")
            signatures.add(signature)
            want(bool(sighting.get("run_at")), f"{where} sighting lacks run_at")
        for transition in defect.get("transitions") or []:
            want(transition.get("from") in STATES,
                 f"{where} transition from {transition.get('from')!r}")
            want(transition.get("to") in STATES,
                 f"{where} transition to {transition.get('to')!r}")
            want(bool(transition.get("at")), f"{where} transition lacks at")
            want(isinstance(transition.get("reopen"), bool),
                 f"{where} transition reopen is not a bool")
        if defect.get("state") in CARDED_STATES:
            want(bool(defect.get("card")), f"{where} is {defect['state']} without a card")
        if defect.get("state") == "regressed":
            want(any(t.get("to") == "regressed" and t.get("reopen")
                     for t in defect.get("transitions") or []),
                 f"{where} is regressed without a reopening transition")
        if defect.get("state") == "verified":
            want(any(t.get("to") == "verified" for t in defect.get("transitions") or []),
                 f"{where} is verified without a verifying transition")
        for row_id in corpus_by_id:
            if re.search(rf"\b{re.escape(row_id)}\b", key):
                errors.append(f"{where} names corpus id {row_id}")
        for row in corpus_by_id.values():
            question = " ".join((row.get("quote") or row.get("title") or "").split())
            if question and question in key:
                errors.append(f"{where} contains question text")

    for item in results:
        for defect_key in item.get("defect_keys") or []:
            want(defect_key in by_key,
                 f"result {item.get('id')!r} names missing defect {defect_key!r}")

    if errors:
        say(f"FAIL ledger: {len(errors)} problem(s)", sys.stderr)
        for error in errors:
            say(f"  {error}", sys.stderr)
        return 1
    sightings = sum(len(defect["sightings"]) for defect in defects)
    say(f"PASS ledger: {len(results)} probes, {answered}/{len(results)} answered, "
        f"{len(defects)} defect(s), {sightings} sighting(s)")
    return 0


# --- self-test --------------------------------------------------------------

def _result(**overrides) -> dict:
    result = {
        "id": "P1", "probe_key": "P1", "question_hash": "0" * 16,
        "status": 200, "outcome": "refused", "route": "Ask \u2014 Notthott",
        "intent": "route", "question": "where do i go", "verdict": "unscored",
        "expected_kind": None, "entity": None,
    }
    result.update(overrides)
    result.setdefault("defect_keys", defects_of(result))
    return result


def self_test() -> int:
    """Identity, classifier and state machine, on bodies the site really returns."""
    failures: list[str] = []
    checks = 0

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
                                     "reason": "seeded", "card": "t_owner",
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
                    verdict="wrong-kind", expected_kind="quest", entity="/item/1",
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
    earned, _ = fold(fixed, [passing], run_id="r3", run_at="2026-12-05T03:00:00+00:00",
                     corpus_ids={"P1"}, complete=True)
    check(earned[0]["state"] == "verified",
          f"a complete passing run left the defect {earned[0]['state']}")
    orphaned, _ = fold(fixed, [], run_id="r4", run_at="2026-12-05T04:00:00+00:00",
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

    # --- case 8: --verify bites on a blinded ledger -------------------------
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        corpus_path = scratch / "corpus.json"
        corpus_path.write_text(json.dumps({"questions": [
            {"id": "P1", "quote": "one"}, {"id": "P2", "quote": "two"}]}),
            encoding="utf-8")
        ledger_path = scratch / "ledger.json"
        defect_rows, _ = fold([], [a, b], run_id="r1",
                              run_at="2026-12-05T01:00:00+00:00",
                              corpus_ids={"P1", "P2"}, complete=True)
        document = {"schema": SCHEMA, "probes": 2, "results": [a, b],
                    "outcomes": {"searched": 2}, "pass_rate": 0.0,
                    "defects": defect_rows}

        def blind(mutator) -> int:
            copy = json.loads(json.dumps(document))
            mutator(copy)
            ledger_path.write_text(json.dumps(copy), encoding="utf-8")
            return verify(ledger_path, corpus_path, quiet=True)

        check(blind(lambda doc: None) == 0, "a valid ledger failed --verify")
        check(blind(lambda doc: doc["defects"].append(
            json.loads(json.dumps(doc["defects"][0])))) == 1,
            "--verify passed a duplicated defect")
        check(blind(lambda doc: doc["outcomes"].update(searched=3)) == 1,
            "--verify passed arithmetic that disagrees with the rows")

        def names_probe(doc):
            doc["defects"][0]["defect_key"] = "ask:P1#no-route"
            doc["defects"][0]["subject"] = "P1"
            doc["results"][0]["defect_keys"] = ["ask:P1#no-route"]
            doc["results"][1]["defect_keys"] = ["ask:P1#no-route"]
            doc["defects"][0]["sightings"] = [
                {"run_id": "r1", "run_at": "2026-12-05T01:00:00+00:00",
                 "probe_key": "P1"}]
        check(blind(names_probe) == 1,
              "--verify passed a defect_key that names a probe id")

        def unearned(doc):
            doc["defects"][0]["state"] = "verified"
            doc["defects"][0]["card"] = "t_owner"
        check(blind(unearned) == 1,
              "--verify passed a verified defect with no verifying transition")

    if failures:
        print(f"FAIL self-test: {len(failures)} check(s)")
        for failure in failures:
            print(f"  {failure}")
        return 1
    print(f"PASS self-test: {checks} check(s)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://127.0.0.1:8765",
                        help="the deployed site to ask (default the local dev server)")
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--out", type=Path, default=LEDGER)
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--limit", type=int, default=0, help="ask only the first N probes")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--verify", action="store_true",
                        help="assert the ledger's shape, arithmetic and keys")
    parser.add_argument("--migrate", action="store_true",
                        help="re-run the corpus and re-key the ledger as schema 2")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.verify:
        return verify(args.out, args.corpus)
    return run(args.base, args.corpus, args.out, args.timeout, args.limit,
               migrate=args.migrate)


if __name__ == "__main__":
    raise SystemExit(main())
