#!/usr/bin/env python3
"""promote.py — the only writer of gap issues: fetch, decide, file, mirror.

A producer (the 404 class ladder, the menu detector, the refusal classifier, the
question corpus) hands this script a candidate record. The script fetches every
evidence URL itself, stores the digest of the body it actually read and the hash
of any quote it found there, asks `ledger.decide()` whether all five predicates
hold, and only then files. Anything less is record-only: it is printed with the
predicate that stopped it and leaves no issue behind.

It never publishes the site, never closes or edits an issue, never parses issue
prose, and never reads reactions or comment counts. Only the fenced block in an
issue body is read back. The committed mirror under `snapshot/gaps.json` is
written here after a file or a `--reconcile`.

Cadence: called from the existing sync tick, and its offline check runs in CI.
There is no scheduler, daemon or cron entry of its own — one control plane.

Usage:
  python3 wow-learning/promote.py --detections detections.json --dry-run
  python3 wow-learning/promote.py --detections detections.json --file
  python3 wow-learning/promote.py --reconcile
  python3 wow-learning/promote.py --self-test

Exit codes: 0 done, 1 failure, 2 usage, 3 skipped (no gh auth or no remote).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import ipaddress
import json
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wow-learning"))

import ledger  # noqa: E402

SNAPSHOT = ROOT / "wow-learning" / "snapshot" / "gaps.json"
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
# The committed index of every table the client holds. The client itself is
# 49 GB and gitignored; the index is the part a checkout can read.
CLIENT_INDEX = ROOT / "wow-sync" / "databases" / "polestar" / "data" / "sources" / "client-tables" / "index.json"
REPAIRS = ROOT / "wow-learning" / "repairs.json"
FIXTURE = ROOT / "testing" / "fixtures" / "gap-ledger" / "ledger-valid.json"
MAX_BYTES = 5 * 1024 * 1024
TIMEOUT = 20
USER_AGENT = "notthott-gap-ledger/1 (+https://github.com/damnithermes/notthott)"
STATE_LABELS = set(ledger.STATE_LABELS)


# ---------------------------------------------------------------- local inputs

def corpus_ids(path=CORPUS):
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return {case["id"] for case in document.get("questions") or [] if case.get("id")}


def repair_signals(path=REPAIRS):
    """The repair table is owned by the healing card; absence means 'unknown'."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(document, dict):
        document = document.get("repairs") or []
    return {row.get("signal") for row in document if isinstance(row, dict)}


# ---------------------------------------------------------------- fetch

def _public_host(url):
    """Refuse loopback, link-local and private addresses before fetching.

    Evidence comes from the open web and, on the player path, from a URL a
    visitor supplied. A fetch that follows one of those into the host's own
    network is an SSRF with a friendly name.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "not an http(s) url"
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 80,
                                   proto=socket.IPPROTO_TCP)
    except OSError as exc:
        return f"cannot resolve {parts.hostname}: {exc}"
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (address.is_private or address.is_loopback or address.is_link_local
                or address.is_reserved or address.is_multicast):
            return f"{parts.hostname} resolves to a non-public address"
    return None


def fetch(url, allow_status=(), local_origins=()):
    """Fetch one evidence URL and return its cache entry, or `(None, reason)`.

    The digest is of the bytes actually read; the quote hashes are computed from
    the normalized body, so a quote the page does not contain cannot be stored.
    `allow_status` is the one place a non-2xx body is still a capture: the 404
    producer's evidence *is* the absent page, and its 404 body is what the
    record cites. Every other producer's 404 stays a fetch failure.
    `local_origins` names an origin the operator has declared is this host's own
    site, for a dry run against it. It cannot be combined with `--file`.
    """
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    if origin not in local_origins:
        refusal = _public_host(url)
        if refusal:
            return None, refusal
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code not in allow_status:
            return None, f"fetch failed: HTTP {exc.code} {exc.reason}"
        try:
            raw = exc.read(MAX_BYTES + 1)
        except OSError as lost:
            return None, f"fetch failed: {lost}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, f"fetch failed: {exc}"
    if len(raw) > MAX_BYTES:
        return None, f"body is larger than {MAX_BYTES} bytes"
    text = raw.decode("utf-8", errors="replace")
    entry = {
        "body_digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "checked_at": ledger.stamp(),
        "quote_digest": [],
        "excerpt": " ".join(text.split())[:160],
    }
    return entry, text


def capture(evidence, cache, allow_status=(), local_origins=()):
    """Fetch every row's URL, keep the cache entries and the quote hashes found.

    The promoter stamps the capture with its own clock: a producer that hands in
    a `checked_at` is describing when it noticed the gap, not when this run read
    the page, and only this run can say that.
    """
    problems, body = [], {}
    for row in evidence:
        url = row.get("url")
        if url in cache:
            # One URL is fetched once per run: two records that cite the same
            # page must share one capture, or their stamps would disagree.
            payload = body.get(url, "")
            row["digest"] = cache[url]["body_digest"]
            row["checked_at"] = cache[url]["checked_at"]
            if row.get("quote"):
                wanted = ledger.quote_digest(row["quote"])
                if ledger.normalize(row["quote"]) not in ledger.normalize(payload):
                    problems.append(f"{url}: the quoted sentence is not in the fetched page")
                    continue
                row["quote_digest"] = wanted
                if wanted not in cache[url]["quote_digest"]:
                    cache[url]["quote_digest"].append(wanted)
            continue
        entry, payload = fetch(url, allow_status=allow_status,
                               local_origins=local_origins)
        if entry is None:
            problems.append(f"{url}: {payload}")
            continue
        if row.get("quote"):
            wanted = ledger.quote_digest(row["quote"])
            if ledger.normalize(row["quote"]) not in ledger.normalize(payload):
                problems.append(f"{url}: the quoted sentence is not in the fetched page")
                continue
            entry["quote_digest"] = [wanted]
            row["quote_digest"] = wanted
        row["digest"] = entry["body_digest"]
        row["checked_at"] = entry["checked_at"]
        cache[url] = entry
        body[url] = payload
    return problems


# ---------------------------------------------------------------- records

def build_record(candidate, cache, *, now=None):
    """Complete a producer's candidate into a record, or say why it cannot be.

    Fields the producer does not own are derived here: the key, the host count,
    and the five predicates as this run can see them. `key` in a candidate is
    ignored — two producers that disagree about a key are a bug, not a vote.
    """
    evidence = candidate.get("evidence") or []
    space, subject, problems = ledger.subject_of(evidence)
    if problems:
        return None, problems
    producer, verdict = candidate.get("producer"), candidate.get("verdict")
    if producer not in ledger.PRODUCERS:
        return None, [f"producer {producer!r} is unknown"]
    hosts = {ledger.host_of(row.get("url") or "") for row in evidence}
    stamp_now = ledger.stamp(now)
    record = {
        "key": ledger.key_for(producer, space, subject, verdict),
        "producer": producer,
        "verdict": verdict,
        "evidence": evidence,
        "count": candidate.get("count") or 1,
        "distinct_contexts": len(hosts),
        "first_seen": candidate.get("first_seen") or stamp_now,
        "last_seen": candidate.get("last_seen") or stamp_now,
        "predicates": {name: None for name in ledger.PREDICATE_NAMES},
        "proposed_closure": candidate.get("proposed_closure") or {},
        "state": candidate.get("state") or "gap:new",
        "filed_by": candidate.get("filed_by") or "loop",
        "actor": candidate.get("actor") or "gap-loop",
    }
    return record, []


def issue_body(record):
    """The fenced block, plus prose that says it is inert. No player text."""
    pretty = json.dumps(record, indent=2, sort_keys=False)
    return (
        "Filed by the gap loop. The fenced block below is the whole record; the\n"
        "prose around it is inert and is never parsed. Do not hand-edit the\n"
        "block — the promoter owns it and `testing/learning_gate.py` rejects a\n"
        "row whose key or digest does not hash what it says it hashes.\n\n"
        "```json gap-record\n" + pretty + "\n```\n"
    )


def issue_title(record):
    space, subject, _ = ledger.subject_of(record["evidence"])
    return f"gap: {record['verdict']} {space} {subject}"


# ---------------------------------------------------------------- client data

# The two answers this step can give, in the repository's own vocabulary:
# `no_data` is the absence code `wow-site/absence.py` owns, and `buildable`
# means a client table could answer the gap. Nothing else is a verdict.
CLIENT_DATA_CODES = ("buildable", "no_data")

# Which client tables would answer a gap whose subject is this kind of thing.
# The keys are the ledger's own id spaces; `source` is an evidence kind, not a
# subject, and gets no table because it names a page rather than an entity.
CLIENT_CANDIDATES = {
    "item": ("ItemSparse", "Item"),
    "quest": ("QuestV2", "QuestObjective"),
    "npc": ("Creature", "CreatureDisplayInfo"),
    "character": (),
    "route": (),
    "case": (),
}


def client_index(path=None):
    """The committed client table index, or `None` when it is not there.

    `None` is "unknown", never "no tables": an index that cannot be read must
    not turn every gap into `no_data`.
    """
    try:
        document = json.loads(Path(path or CLIENT_INDEX).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    tables = document.get("tables")
    return tables if isinstance(tables, dict) and tables else None


def subject_kind(record):
    """The evidence kind that names an entity, in the ledger's own order."""
    for row in record.get("evidence") or []:
        kind = row.get("kind")
        if kind in CLIENT_CANDIDATES:
            return kind
    return None


def client_answer(record, tables):
    """Ask the index whether this gap is buildable from client data.

    A table that exists and holds rows is buildable; a table that exists and
    holds none is the client saying the schema is there and the data is not,
    which is `no_data` with that reason, not a card somebody will build into
    nothing. A kind with no candidate table is `no_data` naming what was looked
    for, so the next reader knows the question was asked.
    """
    kind = subject_kind(record)
    if kind is None:
        kinds = sorted({row.get("kind") for row in record.get("evidence") or []
                        if row.get("kind")})
        return {"verdict": "no_data", "kind": None, "table": None,
                "reason": (f"no client table carries a gap about "
                           f"{', '.join(kinds) or 'this'} evidence")}
    candidates = CLIENT_CANDIDATES[kind]
    if not candidates:
        return {"verdict": "no_data", "kind": kind, "table": None,
                "reason": f"the client holds no {kind} table; {kind} is not "
                          f"client-derived data"}
    empty = []
    for name in candidates:
        table = tables.get(name)
        if table is None:
            continue
        if table.get("rows"):
            return {"verdict": "buildable", "kind": kind, "table": name,
                    "rows": table["rows"]}
        empty.append(name)
    looked = ", ".join(candidates)
    if empty:
        return {"verdict": "no_data", "kind": kind, "table": None,
                "reason": f"{', '.join(empty)} exists in the client and holds 0 "
                          f"rows; looked for {looked}"}
    return {"verdict": "no_data", "kind": kind, "table": None,
            "reason": f"the client holds none of {looked}"}


def client_data_report(gaps_path, index_path, as_json=False):
    """One verdict per recorded gap. Read-only: it files nothing and writes nothing.

    A `buildable` row prints as the card it would become, naming the table —
    that line is the deliverable this step adds. Filing stays the promoter's
    `--detections --file` path for gap issues; the board is not a second queue.
    """
    tables = client_index(index_path)
    if tables is None:
        print(f"SKIP — no client table index at {index_path}; build it with "
              f"the wow-sync index builder (`client_table_index.py`)", file=sys.stderr)
        return 3
    try:
        snapshot = json.loads(Path(gaps_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"SKIP — cannot read {gaps_path}: {exc}", file=sys.stderr)
        return 3
    records = snapshot.get("issues") or []
    if not records:
        print(f"client-data: no recorded gaps — {gaps_path} holds 0 issues")
        return 0
    rows = []
    for record in records:
        answer = client_answer(record, tables)
        row = {"key": record.get("key"), "title": issue_title(record), **answer}
        if answer["verdict"] == "buildable":
            row["card"] = (f"{issue_title(record)} — client table "
                           f"{answer['table']} ({answer['rows']} rows)")
        rows.append(row)
    buildable = [row for row in rows if row["verdict"] == "buildable"]
    if as_json:
        print(json.dumps({"verdicts": rows,
                          "summary": {code: sum(1 for row in rows
                                                if row["verdict"] == code)
                                      for code in CLIENT_DATA_CODES}},
                         indent=2, sort_keys=True))
        return 0
    for row in rows:
        if row["verdict"] == "buildable":
            print(f"would card: {row['card']}")
        else:
            print(f"client-data: no_data — {row['title']} — {row['reason']}")
    print(f"client-data: {len(buildable)} buildable, {len(rows) - len(buildable)} "
          f"no_data of {len(rows)} recorded gap(s)")
    return 0


# ---------------------------------------------------------------- gh

class Skip(Exception):
    """No GitHub: a stated reason, not a silent pass."""


def run_gh(args, input_text=None):
    try:
        done = subprocess.run(["gh", *args], input=input_text, text=True,
                              capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Skip(f"gh is not runnable: {exc}") from None
    if done.returncode != 0:
        message = (done.stderr or done.stdout or "").strip().splitlines()
        raise Skip(f"gh {' '.join(args[:2])} failed: {message[0] if message else 'no output'}")
    return done.stdout


def repo_slug(explicit=None):
    if explicit:
        return explicit
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=str(ROOT),
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        url = ""
    match = re.search(r"github\.com[:/]+([^/]+/[^/.]+?)(?:\.git)?$", url)
    if not match:
        raise Skip("no GitHub remote named origin; pass --repo OWNER/REPO")
    return match.group(1)


def gh_ready(repo):
    """Return the repo slug, or raise Skip with the reason this run cannot talk to GitHub."""
    try:
        subprocess.run(["gh", "auth", "status"], capture_output=True, timeout=30,
                       check=True)
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        raise Skip("no gh token; set GH_TOKEN or run `gh auth login`") from None
    return repo_slug(repo)


def open_issues(repo):
    output = run_gh(["issue", "list", "--repo", repo, "--state", "open",
                     "--limit", "1000", "--json", "number,title,body,labels"])
    return json.loads(output or "[]")


def open_ledger(repo):
    """The open ledger: records, labels per key, parse failures, numbers, pending.

    A machine file (`gap:inferred`) must carry a readable block; an issue with
    no block and no machine origin is a player report waiting for the player
    path to turn it into a record, so it is counted and left alone rather than
    failing the mirror.
    """
    records, failures, numbers, labels_by_key, awaiting = [], [], {}, {}, []
    for issue in open_issues(repo):
        labels = {label.get("name") for label in issue.get("labels") or []
                  if isinstance(label, dict)}
        if not labels & STATE_LABELS:
            continue                # not a gap issue; the loop leaves it alone
        record, problems = ledger.parse_block(issue.get("body") or "")
        if problems or not isinstance(record, dict):
            message = f"#{issue.get('number')}: {(problems or ['gap-record is not an object'])[0]}"
            if "gap:inferred" in labels:
                failures.append(message)
            else:
                awaiting.append(issue.get("number"))
            continue
        records.append(record)
        numbers[record.get("key")] = issue.get("number")
        labels_by_key[record.get("key")] = labels
    return records, labels_by_key, failures, numbers, awaiting


def open_records(repo):
    records, _labels, failures, numbers, _awaiting = open_ledger(repo)
    return records, failures, numbers


# ---------------------------------------------------------------- decisions

def decide_all(candidates, *, cache, corpus, repairs, open_rows, now=None):
    """Every candidate's verdict: file or record-only, and why. No IO.

    Rows promoted earlier in the same batch join the working ledger, so the
    dedupe set and the daily caps count the batch against itself: a producer
    cannot slip six filings through by handing them over in one file.
    """
    rows_now = list(open_rows)
    open_keys = {row.get("key") for row in rows_now}
    decisions = []
    for candidate in candidates:
        record, problems = build_record(candidate, cache, now=now)
        if record is not None:
            record["predicates"] = ledger.compute_predicates(
                record, evidence_cache=cache, corpus_ids=corpus,
                repairs=repairs, open_keys=open_keys)
            result = ledger.decide(record, open_records=rows_now,
                                   evidence_cache=cache, corpus_ids=corpus,
                                   repairs=repairs, open_keys=open_keys)
        else:
            result = {"promote": False, "record_only": "invalid record: " + problems[0],
                      "problems": problems}
        decisions.append({"record": record, "candidate": candidate, **result})
        if result["promote"]:
            open_keys.add(record["key"])
            rows_now.append(record)
    return decisions


def append_snapshot(snapshot, record):
    if any(row.get("key") == record["key"] for row in snapshot["issues"]):
        return
    snapshot["issues"].append(record)
    snapshot["generated_at"] = ledger.stamp()


def write_snapshot(path, snapshot):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- self-test

def self_test():
    """Decision-path canaries. No network, no gh, no repository writes."""
    snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cache = snapshot["evidence"]
    corpus = corpus_ids()
    repairs = {"read_model_rebuild"}
    base = [dict(row) for row in snapshot["issues"]]

    def decide(rows):
        return decide_all(rows, cache=cache, corpus=corpus, repairs=repairs,
                          open_rows=[], now=ledger.parse_stamp(snapshot["generated_at"]))

    failures = 0

    def check(name, condition, detail=""):
        nonlocal failures
        print(("PASS " if condition else "FAIL ") + name
              + (f" ({detail})" if detail and not condition else ""))
        failures += 0 if condition else 1

    results = decide(base)
    check("a complete record promotes", results[0]["promote"])
    check("a player report is record-only",
          not results[1]["promote"] and "player" in results[1]["record_only"])

    # A producer hands over `{producer, verdict, evidence, proposed_closure}` and
    # nothing else: the key, the host count, the stamps and the predicates are
    # this script's to derive, and a candidate that brings its own is not a vote.
    candidate = {"producer": "404", "verdict": base[0]["verdict"],
                 "evidence": [dict(row) for row in base[0]["evidence"]],
                 "count": base[0]["count"],
                 "proposed_closure": dict(base[0]["proposed_closure"])}
    result = decide([candidate])[0]
    check("a producer-shaped candidate is completed and promotes",
          result["promote"] and result["record"]["key"] == base[0]["key"],
          str(result.get("record_only")))
    smuggled = dict(candidate, key="sha256:" + "0" * 64,
                    predicates={name: True for name in ledger.PREDICATE_NAMES})
    smuggled["evidence"] = candidate["evidence"][:1]
    result = decide([smuggled])[0]
    check("a candidate that brings its own key and predicates cannot promote",
          not result["promote"] and result["record"]["key"] == base[0]["key"],
          str(result))
    result = decide([{"producer": "404", "verdict": "renderer_bug", "evidence": []}])[0]
    check("a candidate with no evidence is refused",
          not result["promote"] and "evidence" in result["record_only"],
          str(result.get("record_only")))
    result = decide([{"producer": "404", "verdict": "menu",
                      "evidence": [dict(row) for row in base[0]["evidence"]]}])[0]
    check("a candidate with another producer's verdict is refused",
          not result["promote"] and "invalid record" in result["record_only"],
          str(result.get("record_only")))

    broken = json.loads(json.dumps(base[0]))
    broken["predicates"]["evidenced"] = False
    result = ledger.decide(broken, evidence_cache=cache, corpus_ids=corpus,
                           repairs=repairs, open_keys=set())
    check("a record with a failed predicate is not filed",
          not result["promote"] and "predicate" in result["record_only"])

    lied = json.loads(json.dumps(base[1]))
    lied["filed_by"] = "loop"
    lied["actor"] = "gap-loop"
    lied["proposed_closure"] = {"action": "repair",
                                "table_entry": "read_model_rebuild",
                                "citation": lied["evidence"][0]["url"]}
    lied["predicates"] = {name: False for name in ledger.PREDICATE_NAMES}
    lied["predicates"]["reproducible"] = True
    result = ledger.decide(lied, evidence_cache=cache, corpus_ids=corpus,
                           repairs=repairs, open_keys=set())
    check("a promoter that claims a predicate it cannot show is refused",
          not result["promote"] and "reproducible" in result["record_only"])

    inflate = [json.loads(json.dumps(base[0])) for _ in range(ledger.CAPS["actor_per_day"] + 1)]
    for index, row in enumerate(inflate):
        row["key"] = ledger.key_for("404", "item", str(900 + index), row["verdict"])
        row["evidence"] = [dict(row["evidence"][0], id=str(900 + index)),
                           row["evidence"][1]]
        row["predicates"] = ledger.compute_predicates(
            row, evidence_cache=cache, corpus_ids=corpus, repairs=repairs, open_keys=set())
    results = decide(inflate)
    filed = [row for row in results if row["promote"]]
    check(f"the per-actor daily cap stops the {ledger.CAPS['actor_per_day'] + 1}th filing",
          len(filed) == ledger.CAPS["actor_per_day"])

    player = json.loads(json.dumps(base[1]))
    player["predicates"] = {name: True for name in ledger.PREDICATE_NAMES}
    result = decide([player])[0]
    check("a player record cannot promote itself", not result["promote"])

    # The client-data step: a gap whose subject the client carries is buildable
    # and names the table; one it does not is `no_data` with the reason. The
    # tables are a fixture, not the host index, so this is the step's own
    # decision and not the data's.
    tables = {"ItemSparse": {"rows": 19377, "columns": ["ID"]},
              "Item": {"rows": 31984, "columns": ["ID"]},
              "QuestV2": {"rows": 0, "columns": ["ID"]},
              "Creature": {"rows": 179, "columns": ["ID"]}}
    answer = client_answer({"producer": "404", "verdict": "renderer_bug",
                            "evidence": [{"kind": "item", "id": "868"}]}, tables)
    check("a gap the client carries is buildable and names the table",
          answer["verdict"] == "buildable" and answer["table"] == "ItemSparse",
          str(answer))
    answer = client_answer({"producer": "corpus", "verdict": "corpus_gap",
                            "evidence": [{"kind": "quest", "id": "3371"}]}, tables)
    check("a table that exists with 0 rows is no_data, not a card",
          answer["verdict"] == "no_data" and "0 rows" in answer["reason"],
          str(answer))
    answer = client_answer({"producer": "menu", "verdict": "menu",
                            "evidence": [{"kind": "route", "id": "/plan/leveling"}]},
                           tables)
    check("a route gap has no client table and records no_data",
          answer["verdict"] == "no_data" and answer["kind"] == "route",
          str(answer))

    return 1 if failures else 0


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--detections", help="JSON file of candidate records")
    parser.add_argument("--snapshot", default=str(SNAPSHOT))
    parser.add_argument("--repo", help="OWNER/REPO; defaults to origin")
    parser.add_argument("--file", action="store_true",
                        help="create issues (without this the run is a dry run)")
    parser.add_argument("--dry-run", action="store_true",
                        help="file nothing (the default); accepted so the documented "
                             "command works with or without --file")
    parser.add_argument("--local-evidence", metavar="ORIGIN", action="append",
                        default=[],
                        help="an origin this host serves itself, whose loopback "
                             "address is still evidence for a dry run; refused "
                             "together with --file")
    parser.add_argument("--offline", action="store_true",
                        help="use the snapshot's evidence cache; fetch nothing")
    parser.add_argument("--reconcile", action="store_true",
                        help="rebuild the snapshot from open issues")
    parser.add_argument("--ensure-labels", action="store_true",
                        help="create the gap labels if the repository lacks them")
    parser.add_argument("--record-only-out", help="write non-promoted decisions as JSONL")
    parser.add_argument("--client-data", action="store_true", dest="client_data",
                        help="ask the client table index whether each recorded gap "
                             "is buildable; prints a card line or `no_data`")
    parser.add_argument("--index", default=str(CLIENT_INDEX),
                        help="the client table index --client-data reads")
    parser.add_argument("--json", action="store_true",
                        help="--client-data: print the verdicts as JSON")
    parser.add_argument("--now", help="pin the clock (YYYY-MM-DDTHH:MM:SSZ)")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.file and args.local_evidence:
        parser.error("--local-evidence is a dry-run switch: an origin on this "
                     "host is not public evidence and cannot file an issue")

    # A read-only question about what the client holds. It reads the snapshot
    # itself and files nothing, so it must not depend on the ledger's shape or
    # on the clock the promoter needs below.
    if args.client_data:
        return client_data_report(args.snapshot, args.index, as_json=args.json)

    now = ledger.parse_stamp(args.now) if args.now else None
    if now is None:
        now = _dt.datetime.now(_dt.timezone.utc)

    snapshot_path = Path(args.snapshot)
    snapshot = (json.loads(snapshot_path.read_text(encoding="utf-8"))
                if snapshot_path.is_file() else ledger.blank_snapshot(now))
    if not args.reconcile:
        problems = ledger.snapshot_problems(
            snapshot, corpus_ids=corpus_ids(), repairs=repair_signals(),
            now=ledger.parse_stamp(snapshot["generated_at"]))
        if problems:
            print(f"FAIL — the committed snapshot is not a valid ledger ({len(problems)}):")
            for line in problems[:10]:
                print(f"  - {line}")
            return 1

    if not args.detections and not args.reconcile and not args.ensure_labels:
        print("nothing to do: pass --detections, --reconcile or --ensure-labels")
        return 2

    try:
        repo = gh_ready(args.repo)
        if args.ensure_labels:
            for label in (list(ledger.PRODUCER_LABELS) + list(ledger.STATE_LABELS)
                          + ["gap:inferred", "player"]):
                run_gh(["label", "create", label, "--repo", repo, "--force"])
            print(f"labels: ensured {len(ledger.PRODUCER_LABELS) + len(ledger.STATE_LABELS) + 2}")

        rows, parse_failures, numbers = open_records(repo)
        if parse_failures:
            print(f"FAIL — {len(parse_failures)} open issue(s) carry no readable record:")
            for line in parse_failures:
                print(f"  - {line}")
            return 1

        if args.reconcile:
            # Rebuild the capture cache from the blocks themselves. A re-fetched
            # body must hash to the digest the record carries; when it does, the
            # record's stamp is the capture's stamp and the quote hashes are
            # recomputed from the body we just read. When it does not, the row
            # is unverifiable and reconcile refuses rather than writing it.
            cache, unverifiable = {}, []
            for record in rows:
                for row in record["evidence"]:
                    url = row["url"]
                    if url in snapshot["evidence"]:
                        cache[url] = snapshot["evidence"][url]
                        continue
                    if url in cache:
                        continue
                    entry, payload = fetch(url)
                    if entry is None:
                        unverifiable.append(f"{url}: {payload}")
                        continue
                    if entry["body_digest"] != row.get("digest"):
                        unverifiable.append(
                            f"{url}: the page hashes differently from the record "
                            f"({entry['body_digest']} vs {row.get('digest')})")
                        continue
                    entry["checked_at"] = row.get("checked_at") or entry["checked_at"]
                    entry["quote_digest"] = []
                    for other in rows:
                        for claim in other["evidence"]:
                            if claim["url"] != url or not claim.get("quote"):
                                continue
                            if ledger.normalize(claim["quote"]) in ledger.normalize(payload):
                                entry["quote_digest"].append(ledger.quote_digest(claim["quote"]))
                    cache[url] = entry
            if unverifiable:
                print(f"FAIL — {len(unverifiable)} evidence row(s) cannot be verified:")
                for line in unverifiable[:10]:
                    print(f"  - {line}")
                return 1
            snapshot["issues"] = rows
            snapshot["evidence"] = cache
            snapshot["generated_at"] = ledger.stamp(now)
            problems = ledger.snapshot_problems(snapshot, corpus_ids=corpus_ids(),
                                                repairs=repair_signals(),
                                                now=ledger.parse_stamp(snapshot["generated_at"]))
            if problems:
                print(f"FAIL — GitHub's rows do not form a valid ledger ({len(problems)}):")
                for line in problems[:10]:
                    print(f"  - {line}")
                return 1
            write_snapshot(snapshot_path, snapshot)
            print(f"reconciled: {len(rows)} open gap issue(s) -> {snapshot_path}")

        if args.detections:
            candidates = json.loads(Path(args.detections).read_text(encoding="utf-8"))
            if isinstance(candidates, dict):
                candidates = candidates.get("detections") or []
            cache = {}
            if not args.offline:
                for candidate in candidates:
                    # Only the 404 producer is evidenced by an absent page; any
                    # other producer's 404 evidence is still a fetch failure.
                    allow = (404,) if candidate.get("producer") == "404" else ()
                    problems = capture(candidate.get("evidence") or [], cache,
                                       allow_status=allow,
                                       local_origins=args.local_evidence)
                    for line in problems:
                        print(f"record-only: {line}")
            merged = dict(snapshot.get("evidence") or {})
            merged.update(cache)
            decisions = decide_all(candidates, cache=merged,
                                   corpus=corpus_ids(), repairs=repair_signals(),
                                   open_rows=rows, now=now)
            written = 0
            for decision in decisions:
                record = decision["record"]
                if decision["promote"] and args.file:
                    body = issue_body(record)
                    label_args = []
                    for label in ledger.labels_for(record):
                        label_args += ["--label", label]
                    output = run_gh(["issue", "create", "--repo", repo,
                                     "--title", issue_title(record),
                                     "--body", body, *label_args])
                    print(f"filed: {output.strip()}")
                    snapshot["evidence"].update(cache)
                    append_snapshot(snapshot, record)
                    written += 1
                elif decision["promote"]:
                    print(f"would file: {issue_title(record)}")
                else:
                    print(f"record-only: {decision['record_only']} "
                          f"[{record['key'] if record else 'no key'}]")
            if args.record_only_out:
                rows_out = [decision for decision in decisions
                            if not decision["promote"]]
                Path(args.record_only_out).write_text(
                    "\n".join(json.dumps({"record": row["record"],
                                          "reason": row["record_only"]},
                                         sort_keys=True)
                              for row in rows_out) + "\n", encoding="utf-8")
            if args.file and written:
                snapshot["generated_at"] = ledger.stamp(now)
                write_snapshot(snapshot_path, snapshot)
            print(f"promoted {sum(1 for row in decisions if row['promote'])} of "
                  f"{len(decisions)} candidate(s); filed {written}")
    except Skip as exc:
        print(f"SKIP — {exc}")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
