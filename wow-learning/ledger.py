#!/usr/bin/env python3
"""ledger.py — one gap record, one key, five predicates, one state machine.

The ledger is GitHub issues and GitHub is the UI, not the database. Every issue
that carries a `gap-record` fence is a row; `snapshot/gaps.json` is the committed
mirror the offline gate reads. This module owns the machine half of the record:
what a valid row is, how its key is derived, when it may be promoted to an
issue, and which label transitions are legal. It opens no sockets and runs no
`gh` command — `promote.py` does the IO and `testing/learning_gate.py` checks
the result.

Why a key and not text
----------------------
`key = sha256(producer + id space + id-or-candidate-set + verdict)`. The id
space is the evidence kind of the subject row (`item`, `quest`, `npc`,
`character`, `route`, `case`); the subject is one id, or the sorted set of ids
when a gap is about several. A subject id is validated against its own shape
before it is hashed, so a sentence cannot become a key: the moment an "id"
contains whitespace or punctuation the record is invalid, not merely unusual.
Raw text never enters the key, and only the fenced block is ever parsed.

The five predicates
-------------------
Promotion needs all five true. `None` means unknown, and unknown is a refusal,
not a maybe:

  reproducible  count >= 2 and distinct hosts >= 2, or the subject is a corpus
                case. One new external source can never promote alone.
  classified    one verdict, from the producer's own set, with a citation URL
                that is among the fetched evidence.
  evidenced     every evidence URL has a stored digest and a capture stamp; a
                claimed quote must hash to one the capture found in the page.
  deduped       no open issue carries the key.
  closable      build names a corpus case, repair names a repair-table signal,
                refuse names a reason code.

Anti-poisoning is structural, not editorial: the record schema is closed, so a
reactions or comment count has nowhere to live; prose is never parsed; a player
record can never leave `gap:new` or claim a predicate; and the caps in `CAPS`
are checked against the open issues themselves, so they need no side ledger.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re

SCHEMA = "notthott-gap-ledger/1"

PRODUCERS = {
    "404": {
        "label": "gap:404",
        "spaces": ("item", "quest", "npc", "character"),
        "verdicts": ("bad_shape", "renderer_bug", "stale_read_model",
                     "recorded_source_gap", "dead"),
    },
    "menu": {
        "label": "gap:menu",
        "spaces": ("route",),
        "verdicts": ("menu",),
    },
    "refusal": {
        "label": "gap:refusal",
        "spaces": ("case",),
        "verdicts": ("refused",),
    },
    "corpus": {
        "label": "gap:corpus",
        "spaces": ("case",),
        "verdicts": ("corpus_gap",),
    },
    # A repair from the healing table that failed verify twice. Its label is the
    # park, not a state: the issue asks a human to look, and the loop will not
    # retry it (heal.py refuses a third attempt).
    "repair": {
        "label": "repair-failed",
        "spaces": ("item", "quest", "npc", "character", "route", "case"),
        "verdicts": ("unrepairable",),
    },
}

STATE_LABELS = ("gap:new", "gap:carded", "gap:built", "gap:refused", "gap:stale")
PRODUCER_LABELS = tuple(entry["label"] for entry in PRODUCERS.values())
FILED_BY = ("loop", "player")
CLOSURE_ACTIONS = {"build": "case", "repair": "table_entry", "refuse": "reason_code"}
PREDICATE_NAMES = ("reproducible", "classified", "evidenced", "deduped", "closable")

# The state machine, as events. There is no `close` event on purpose: the loop
# never closes an issue, and a built or refused row is terminal here.
STATE_TRANSITIONS = {
    "gap:new": {"card": "gap:carded", "stale": "gap:stale"},
    "gap:carded": {"build": "gap:built", "refuse": "gap:refused", "stale": "gap:stale"},
    "gap:stale": {"refresh": "gap:new"},
    "gap:built": {},
    "gap:refused": {},
}

# Per-actor and per-key daily caps. A promoted record is counted from its own
# first_seen against the open issues, so no second usage ledger is needed.
CAPS = {"actor_per_day": 5, "key_per_day": 1}

# A capture older than this is still evidence of what the page said, but it is
# not evidence that it says it now. The row has to say `gap:stale` until it is
# re-fetched; the digest stays valid because it describes the old body.
MAX_EVIDENCE_AGE_DAYS = 30
MIN_QUOTE = 20

RECORD_FIELDS = ("key", "producer", "verdict", "evidence", "count",
                 "distinct_contexts", "first_seen", "last_seen", "predicates",
                 "proposed_closure", "state", "filed_by", "actor")
EVIDENCE_FIELDS = ("kind", "id", "url", "digest", "checked_at")
EVIDENCE_OPTIONAL = ("quote", "quote_digest")

DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
ACTOR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,38}$")
REASON = re.compile(r"^[A-Z][A-Z0-9_]{1,40}$")
SIGNAL = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
ID_SHAPES = {
    "item": re.compile(r"^\d{1,9}$"),
    "quest": re.compile(r"^\d{1,9}$"),
    "npc": re.compile(r"^\d{1,9}$"),
    "character": re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$"),
    "route": re.compile(r"^/[a-z0-9][a-z0-9/_-]{0,80}$"),
    "case": re.compile(r"^[A-Z][0-9]{2}$"),
    # A source id is the publisher's own handle for the thread or page, never
    # the words on it: an id that needs punctuation to be unique is not an id.
    "source": re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$"),
}
BLOCK = re.compile(r"```json[ \t]+gap-record[ \t]*\r?\n(.*?)\r?\n```", re.DOTALL)


# ---------------------------------------------------------------- key + subject

def normalize(text):
    """Whitespace-collapsed, case-folded text for quote comparison."""
    return " ".join(str(text or "").split()).casefold()


def quote_digest(quote):
    return "sha256:" + hashlib.sha256(normalize(quote).encode("utf-8")).hexdigest()


def key_for(producer, space, subject, verdict):
    """`sha256(producer + id space + id-or-candidate-set + verdict)`, hex form."""
    material = "\x1f".join((str(producer), str(space), str(subject), str(verdict)))
    return "sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def subject_of(evidence):
    """Return `(space, subject, problems)` from a record's evidence list.

    The subject is the evidence that carries an id in the ledger's own space;
    `source` rows support it and are not hashed. Two subject kinds in one record
    are not a candidate set, they are two gaps, so that is a failure.
    """
    problems = []
    subjects = [row for row in evidence or []
                if isinstance(row, dict) and row.get("kind") != "source"]
    spaces = sorted({str(row.get("kind")) for row in subjects})
    if not subjects:
        problems.append("evidence has no subject row (item, quest, npc, "
                        "character, route or case)")
        return None, None, problems
    if len(spaces) != 1:
        problems.append(f"evidence spans {len(spaces)} id spaces {spaces}; "
                        "one record is one space")
        return None, None, problems
    ids = sorted({str(row.get("id") or "") for row in subjects})
    if "" in ids:
        problems.append("a subject evidence row has an empty id")
        return None, None, problems
    space = spaces[0]
    shape = ID_SHAPES.get(space)
    if shape is None:
        problems.append(f"unknown id space {space!r}")
        return None, None, problems
    for value in ids:
        if not shape.match(value):
            problems.append(f"id {value!r} is not shaped like a {space} id; "
                            "raw text never becomes a key")
    if problems:
        return None, None, problems
    subject = ids[0] if len(ids) == 1 else "[" + ",".join(ids) + "]"
    return space, subject, problems


def parse_block(body):
    """Parse exactly one fenced `gap-record` block; the rest of the body is inert.

    Returns `(record, problems)`. Two fences are ambiguous and zero means there
    is no machine row, so both are failures for a machine file. Prose is never
    searched for JSON, instructions or expectations.
    """
    blocks = BLOCK.findall(body or "")
    if len(blocks) != 1:
        return None, [f"expected exactly one ```json gap-record fence, found {len(blocks)}"]
    try:
        record = json.loads(blocks[0])
    except json.JSONDecodeError as exc:
        return None, [f"gap-record is not valid JSON: {exc.msg} at line {exc.lineno}"]
    if not isinstance(record, dict):
        return None, ["gap-record must be an object"]
    return record, []


# ---------------------------------------------------------------- validation

def _url_ok(value):
    return isinstance(value, str) and value.startswith(("http://", "https://"))


def host_of(url):
    rest = url.split("://", 1)[1]
    return rest.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].lower()


def _stamp_ok(value):
    if not isinstance(value, str) or not STAMP.match(value):
        return False
    try:
        parse_stamp(value)
    except ValueError:
        return False
    return True


def parse_stamp(value):
    return _dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=_dt.timezone.utc)


def stamp(instant=None):
    return (instant or _dt.datetime.now(_dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def age_days(value, now=None):
    now = now or _dt.datetime.now(_dt.timezone.utc)
    return (now - parse_stamp(value)).total_seconds() / 86400.0


def validate(record, *, evidence_cache=None, corpus_ids=None, repairs=None,
             open_keys=None):
    """Every reason a record is not a valid ledger row. Empty list means valid.

    This is schema and shape only. The five predicates are recomputed by
    `compute_predicates()` and the gate compares them with the stored values, so
    a promoter that talks itself into a promotion is caught at the gate.
    """
    problems = []
    if not isinstance(record, dict):
        return ["record is not an object"]

    unknown = sorted(set(record) - set(RECORD_FIELDS))
    if unknown:
        if {"reactions", "comments", "reaction_count", "comment_count"} & set(unknown):
            problems.append("reactions and comment counts carry no weight")
        problems.append(f"unknown field(s) {unknown}; the schema is closed")
    for field in RECORD_FIELDS:
        if field not in record:
            problems.append(f"missing {field}")
    if problems:
        return problems

    producer = record["producer"]
    spec = PRODUCERS.get(producer)
    if spec is None:
        return [f"producer {producer!r} is not one of {sorted(PRODUCERS)}"]

    if record["verdict"] not in spec["verdicts"]:
        problems.append(f"verdict {record['verdict']!r} is not in the "
                        f"{producer} set {spec['verdicts']}")

    evidence = record["evidence"]
    if not isinstance(evidence, list) or not evidence:
        problems.append("evidence must be a non-empty list")
        evidence = []
    for index, row in enumerate(evidence):
        where = f"evidence[{index}]"
        if not isinstance(row, dict):
            problems.append(f"{where} is not an object")
            continue
        unknown = sorted(set(row) - set(EVIDENCE_FIELDS) - set(EVIDENCE_OPTIONAL))
        if unknown:
            problems.append(f"{where} has unknown field(s) {unknown}")
        for field in EVIDENCE_FIELDS:
            if field not in row:
                problems.append(f"{where} is missing {field}")
        kind = row.get("kind")
        if kind not in ID_SHAPES:
            problems.append(f"{where} kind {kind!r} is unknown")
        elif not isinstance(row.get("id"), str) or not ID_SHAPES[kind].match(row["id"]):
            problems.append(f"{where} id {row.get('id')!r} is not shaped like a {kind} id")
        if not _url_ok(row.get("url")):
            problems.append(f"{where} url is not http(s)")
        if not isinstance(row.get("digest"), str) or not DIGEST.match(row["digest"]):
            problems.append(f"{where} digest is not sha256:<64 hex>")
        if not _stamp_ok(row.get("checked_at")):
            problems.append(f"{where} checked_at is not YYYY-MM-DDTHH:MM:SSZ")
        if "quote" in row:
            quote = row["quote"]
            if not isinstance(quote, str) or len(normalize(quote)) < MIN_QUOTE:
                problems.append(f"{where} quote is too short to be real")
            if row.get("quote_digest") != quote_digest(quote):
                problems.append(f"{where} quote_digest does not hash the quote")
        elif "quote_digest" in row:
            problems.append(f"{where} carries quote_digest with no quote")

    space, subject, subject_problems = subject_of(evidence)
    problems += subject_problems
    if not isinstance(record["key"], str) or not DIGEST.match(record["key"]):
        problems.append("key is not sha256:<64 hex>")
    if space is not None and space not in spec["spaces"]:
        problems.append(f"producer {producer} records a {space} subject; it owns "
                        f"{spec['spaces']}")
    if space is not None and not subject_problems:
        expected = key_for(producer, space, subject, record["verdict"])
        if record["key"] != expected:
            problems.append(f"key {record['key']!r} does not hash the record's "
                            f"producer/space/subject/verdict ({expected})")

    hosts = sorted({host_of(row["url"]) for row in evidence
                    if isinstance(row, dict) and _url_ok(row.get("url"))})
    count = record["count"]
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        problems.append("count must be a positive integer")
    contexts = record["distinct_contexts"]
    if not isinstance(contexts, int) or isinstance(contexts, bool) or contexts < 1:
        problems.append("distinct_contexts must be a positive integer")
    elif contexts != len(hosts):
        problems.append(f"distinct_contexts is {contexts} but the evidence "
                        f"stands on {len(hosts)} host(s)")

    for field in ("first_seen", "last_seen"):
        if not _stamp_ok(record[field]):
            problems.append(f"{field} is not YYYY-MM-DDTHH:MM:SSZ")
    if _stamp_ok(record["first_seen"]) and _stamp_ok(record["last_seen"]):
        if parse_stamp(record["first_seen"]) > parse_stamp(record["last_seen"]):
            problems.append("first_seen is after last_seen")

    predicates = record["predicates"]
    if not isinstance(predicates, dict) or set(predicates) != set(PREDICATE_NAMES):
        problems.append(f"predicates must be exactly {list(PREDICATE_NAMES)}")
    else:
        for name, value in predicates.items():
            if value not in (True, False, None):
                problems.append(f"predicate {name} is {value!r}; true, false or null")
        stored = compute_predicates(record, evidence_cache=evidence_cache,
                                    corpus_ids=corpus_ids, repairs=repairs,
                                    open_keys=open_keys)
        for name in PREDICATE_NAMES:
            if predicates[name] is not stored[name]:
                problems.append(f"predicate {name} claims {predicates[name]!r} but "
                                f"the evidence says {stored[name]!r}")

    closure = record["proposed_closure"]
    if not isinstance(closure, dict):
        problems.append("proposed_closure must be an object")
    else:
        action = closure.get("action")
        if action not in CLOSURE_ACTIONS:
            problems.append(f"closure action {action!r} is not one of "
                            f"{sorted(CLOSURE_ACTIONS)}")
        else:
            needed = CLOSURE_ACTIONS[action]
            value = closure.get(needed)
            if action == "build" and record.get("filed_by") == "player":
                pass            # a report is record-only; it creates the case demand
            elif not isinstance(value, str) or not value.strip():
                problems.append(f"closure {action} needs {needed}")
            elif action == "build":
                if corpus_ids is not None and value not in corpus_ids:
                    problems.append(f"build case {value!r} is not in the corpus")
            elif action == "repair":
                if not SIGNAL.match(value):
                    problems.append(f"repair signal {value!r} is not a table signal")
                elif repairs is not None and value not in repairs:
                    problems.append(f"repair signal {value!r} is not in repairs.json")
            elif action == "refuse" and not REASON.match(value):
                problems.append(f"refuse reason {value!r} is not a reason code")
        citation = closure.get("citation")
        if citation is not None:
            if not _url_ok(citation):
                problems.append("closure citation is not http(s)")
            elif citation not in {row.get("url") for row in evidence}:
                problems.append("closure citation is not one of the fetched urls")

    if record["state"] not in STATE_LABELS:
        problems.append(f"state {record['state']!r} is not a gap state label")
    if record["filed_by"] not in FILED_BY:
        problems.append(f"filed_by {record['filed_by']!r} is not loop or player")
    if not isinstance(record["actor"], str) or not ACTOR.match(record["actor"]):
        problems.append(f"actor {record['actor']!r} is not a handle")

    problems += _player_problems(record)
    problems += _state_action_problems(record)
    return problems


def _player_problems(record):
    """A player record is demand, never a promotion and never a spec."""
    if record.get("filed_by") != "player":
        return []
    problems = []
    if record.get("state") != "gap:new":
        problems.append("a player-filed record cannot leave gap:new")
    predicates = record.get("predicates") or {}
    claimed = [name for name, value in predicates.items() if value is True]
    if claimed:
        problems.append(f"a player-filed record cannot claim predicate(s) {claimed}")
    return problems


def _state_action_problems(record):
    action = (record.get("proposed_closure") or {}).get("action")
    state = record.get("state")
    if state == "gap:refused" and action != "refuse":
        return ["a gap:refused row needs a refuse closure"]
    if state == "gap:built" and action == "refuse":
        return ["a gap:built row cannot carry a refuse closure"]
    return []


# ---------------------------------------------------------------- predicates

def compute_predicates(record, *, evidence_cache, corpus_ids, repairs, open_keys):
    """Recompute the five predicates from evidence. `None` is an open question.

    A player record is demand, not a promotion: it is never evaluated, so every
    predicate is false. That is also what keeps a report from borrowing the
    credibility of the machine that filed beside it.
    """
    if record.get("filed_by") == "player":
        return {name: False for name in PREDICATE_NAMES}
    return {
        "reproducible": _reproducible(record, corpus_ids),
        "classified": _classified(record, evidence_cache),
        "evidenced": _evidenced(record, evidence_cache),
        "deduped": None if open_keys is None else record.get("key") not in open_keys,
        "closable": _closable(record, corpus_ids, repairs),
    }


def _reproducible(record, corpus_ids):
    """Two independent captures, or a corpus case that already demands the gap."""
    observed = record.get("count") if isinstance(record.get("count"), int) else 0
    contexts = record.get("distinct_contexts")
    independent = observed >= 2 and isinstance(contexts, int) and contexts >= 2
    space, subject, _ = subject_of(record.get("evidence") or [])
    if space == "case" and corpus_ids is not None and subject in corpus_ids:
        return True                 # the gap is the corpus case itself
    case = (record.get("proposed_closure") or {}).get("case")
    if case:
        if corpus_ids is None:
            return True if independent else None
        if case in corpus_ids:
            return True
    return bool(independent)


def _citation(record):
    return (record.get("proposed_closure") or {}).get("citation")


def _classified(record, evidence_cache):
    producer = PRODUCERS.get(record.get("producer"))
    if producer is None or record.get("verdict") not in producer["verdicts"]:
        return False
    citation = _citation(record)
    if not _url_ok(citation):
        return False
    rows = [row for row in record.get("evidence") or [] if row.get("url") == citation]
    if not rows:
        return False
    if evidence_cache is None:
        return None
    cached = evidence_cache.get(citation)
    if not isinstance(cached, dict):
        return False
    return cached.get("body_digest") == rows[0].get("digest")


def _evidenced(record, evidence_cache):
    evidence = record.get("evidence") or []
    if not evidence:
        return False
    if evidence_cache is None:
        return None
    for row in evidence:
        url = row.get("url")
        cached = evidence_cache.get(url)
        if not isinstance(cached, dict):
            return False
        if cached.get("body_digest") != row.get("digest"):
            return False
        if cached.get("checked_at") != row.get("checked_at"):
            return False
        if row.get("quote"):
            found = cached.get("quote_digest") or []
            if row.get("quote_digest") not in found:
                return False
    return True


def evidence_integrity(record, evidence_cache):
    """Named integrity failures: a stale digest, a missing capture, a lost quote.

    Kept separate from the predicate so the gate can say *why* it refused a row
    rather than only that `evidenced` came back false.
    """
    out, cache = [], evidence_cache or {}
    for row in record.get("evidence") or []:
        url = row.get("url")
        cached = cache.get(url)
        if not isinstance(cached, dict):
            out.append(f"no captured copy for {url}")
            continue
        if cached.get("body_digest") != row.get("digest"):
            out.append(f"stale digest for {url}: the record says {row.get('digest')}, "
                       f"the stored capture says {cached.get('body_digest')}")
        if cached.get("checked_at") != row.get("checked_at"):
            out.append(f"capture stamp for {url} does not match the record")
        if row.get("quote") and row.get("quote_digest") not in (cached.get("quote_digest") or []):
            out.append(f"quote not in the captured page for {url}")
    return out


def _closable(record, corpus_ids, repairs):
    closure = record.get("proposed_closure") or {}
    action = closure.get("action")
    if action not in CLOSURE_ACTIONS:
        return False
    needed = CLOSURE_ACTIONS[action]
    value = closure.get(needed)
    if not isinstance(value, str) or not value.strip():
        return False
    if action == "build":
        if corpus_ids is None:
            return None
        return value in corpus_ids
    if action == "repair":
        if not SIGNAL.match(value):
            return False
        if repairs is None:
            return None
        return value in repairs
    return bool(REASON.match(value))


# ---------------------------------------------------------------- caps + labels

def labels_for(record):
    """The labels an issue carrying this record must wear, one per axis."""
    labels = [PRODUCERS[record["producer"]]["label"], record["state"]]
    labels.append("gap:inferred" if record.get("filed_by") == "loop" else "player")
    return sorted(labels)


def cap_problems(record, open_records):
    """Per-actor and per-key daily caps, counted from the ledger itself."""
    day = str(record.get("first_seen") or "")[:10]
    key = record.get("key")
    actor = record.get("actor")
    problems = []
    same_actor = [row for row in open_records
                  if row.get("filed_by") == "loop" and row.get("actor") == actor
                  and str(row.get("first_seen") or "")[:10] == day]
    if len(same_actor) >= CAPS["actor_per_day"]:
        problems.append(f"actor {actor} already filed {len(same_actor)} gaps on {day} "
                        f"(cap {CAPS['actor_per_day']})")
    same_key = [row for row in open_records
                if row.get("key") == key
                and str(row.get("first_seen") or "")[:10] == day]
    if len(same_key) >= CAPS["key_per_day"]:
        problems.append(f"key {key} was already filed on {day} "
                        f"(cap {CAPS['key_per_day']})")
    return problems


def next_state(current, event):
    """Apply one state-machine event, or raise on an illegal transition."""
    try:
        return STATE_TRANSITIONS[current][event]
    except KeyError:
        raise ValueError(f"{event!r} is not legal from {current!r}; "
                         f"legal: {sorted(STATE_TRANSITIONS.get(current, {}))}") from None


def decide(record, *, open_records=None, evidence_cache=None, corpus_ids=None,
           repairs=None, open_keys=None):
    """The promoter's whole decision: file, or record-only and say why.

    `open_records` is the open ledger (for caps); `open_keys` is the dedupe set.
    A player record and an invalid record can never promote, whatever the
    evidence says, and a single unproven predicate is enough to refuse.
    """
    problems = validate(record, evidence_cache=evidence_cache,
                        corpus_ids=corpus_ids, repairs=repairs,
                        open_keys=open_keys)
    # Dedupe is a decision, not a schema defect: report it as its own reason even
    # though validate() also sees the stored `deduped` predicate disagree.
    problems = [line for line in problems if "predicate deduped" not in line]
    if problems:
        return {"promote": False, "record_only": "invalid record: " + problems[0],
                "problems": problems}
    if record["filed_by"] == "player":
        return {"promote": False, "record_only": "player-filed records never auto-promote",
                "problems": []}
    if open_keys is not None and record["key"] in open_keys:
        return {"promote": False, "record_only": "an open issue carries this key",
                "problems": []}
    caps = cap_problems(record, open_records or [])
    if caps:
        return {"promote": False, "record_only": caps[0], "problems": caps}
    stored = record["predicates"]
    falsey = [name for name in PREDICATE_NAMES if stored[name] is not True]
    if falsey:
        return {"promote": False,
                "record_only": "predicate(s) not true: " + ", ".join(falsey),
                "problems": []}
    return {"promote": True, "record_only": None, "problems": []}


# ---------------------------------------------------------------- snapshot

def snapshot_problems(snapshot, *, corpus_ids=None, repairs=None, now=None,
                      strict_predicates=True):
    """Everything wrong with the committed mirror of the open ledger.

    `strict_predicates` is the canary that matters: a loop-filed issue whose
    stored predicates say all five hold must still hold when recomputed from the
    evidence. A promoter that filed on a failed predicate has no way to hide.
    """
    problems = []
    if not isinstance(snapshot, dict):
        return ["snapshot is not an object"]
    if snapshot.get("schema") != SCHEMA:
        problems.append(f"snapshot schema is {snapshot.get('schema')!r}, not {SCHEMA!r}")
    if not _stamp_ok(snapshot.get("generated_at")):
        problems.append("snapshot generated_at is not a stamp")
    issues = snapshot.get("issues")
    evidence_cache = snapshot.get("evidence")
    if not isinstance(issues, list):
        return problems + ["snapshot issues is not a list"]
    if not isinstance(evidence_cache, dict):
        return problems + ["snapshot evidence is not an object"]

    seen = {}
    for index, cached in evidence_cache.items():
        if not _url_ok(index):
            problems.append(f"evidence cache key {index!r} is not http(s)")
        if not isinstance(cached, dict):
            problems.append(f"evidence cache {index!r} is not an object")
            continue
        if not isinstance(cached.get("body_digest"), str) or not DIGEST.match(cached["body_digest"]):
            problems.append(f"evidence cache {index!r} has no body_digest")
        if not _stamp_ok(cached.get("checked_at")):
            problems.append(f"evidence cache {index!r} has no checked_at stamp")
        hashes = cached.get("quote_digest", [])
        if not isinstance(hashes, list) or any(not DIGEST.match(str(item)) for item in hashes):
            problems.append(f"evidence cache {index!r} has a malformed quote_digest list")

    # Dedupe is replayed against the *other* open rows: the value the promoter
    # stored is the one it saw before its own issue existed, so subtracting this
    # row's key is what makes the replay the same question.
    all_keys = {record.get("key") for record in issues if isinstance(record, dict)}

    for index, record in enumerate(issues):
        where = f"issue[{index}]"
        own_key = record.get("key") if isinstance(record, dict) else None
        row_problems = validate(record, evidence_cache=evidence_cache,
                                corpus_ids=corpus_ids, repairs=repairs,
                                open_keys=all_keys - {own_key})
        problems += [f"{where}: {line}" for line in row_problems]
        key = record.get("key") if isinstance(record, dict) else None
        if isinstance(record, dict):
            problems += [f"{where}: {line}"
                         for line in evidence_integrity(record, evidence_cache)]
        if key in seen:
            problems.append(f"{where}: key {key} is already carried by {seen[key]} "
                            "(the ledger will not hold one gap twice)")
        elif key is not None:
            seen[key] = where
        if isinstance(record, dict) and record.get("filed_by") == "loop":
            stored = record.get("predicates") or {}
            if strict_predicates:
                falsey = [name for name in PREDICATE_NAMES if stored.get(name) is not True]
                if falsey:
                    problems.append(f"{where}: loop-filed on failed predicate(s) {falsey}")
            age = [age_days(row.get("checked_at"), now=now)
                   for row in record.get("evidence") or []
                   if _stamp_ok(row.get("checked_at"))]
            # Only a live row needs fresh evidence. A refused or built row is
            # terminal, and a stale row already says it needs a re-fetch.
            if (age and max(age) > MAX_EVIDENCE_AGE_DAYS
                    and record.get("state") in ("gap:new", "gap:carded")):
                problems.append(f"{where}: evidence is {max(age):.0f} days old; "
                                "the row must be gap:stale until re-fetched")
        caps = cap_problems(record, [row for row in issues if row is not record]) \
            if isinstance(record, dict) else []
        problems += [f"{where}: {line}" for line in caps]
    return problems


def labels_match(record, labels):
    """Compare an issue's labels with the labels its record derives."""
    return sorted(labels) == labels_for(record)


def blank_snapshot(generated_at=None):
    return {"schema": SCHEMA, "generated_at": stamp(generated_at),
            "issues": [], "evidence": {}}


def load_json(path):
    import pathlib
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
