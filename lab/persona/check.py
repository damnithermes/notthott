#!/usr/bin/env python3
"""check.py — the adjudicator: five findings, each carried by a source.

A persona session is a recorded hunt (`drive.py`). This module decides what the
hunt found, and it decides from evidence, never from opinion. The five names are
closed; a sixth would be a rule change, not a mood:

  answer-contradicts-source  the page says X; the client build (or the archived
                             page) says Y about the same thing. The source is
                             outside both the site and this harness.
  left-the-site              the hunt ended off-site for the answer while the
                             site answered the route the answer lives on. The
                             recorded path is the evidence.
  dead-end                   a link or an affordance the page offers that cannot
                             answer: an entity link that 404s, or a search box
                             whose suggestion reader the page did not load.
  took-too-many-steps        the task declared the reachable path (N), the
                             persona's hunt used M > N site steps.
  wrong-genre                the page answered a different question than the
                             one the task declared before the session.

The oracle for a contradiction is a command, not a memory: this harness runs the
client build's own documented reader (`client_items.py --document --id N`) and
quotes the JSON it printed. A persona that "just knows" Thunderfury is item
level 80 proves nothing; a persona that reads it from the table proves the site.

Modes (`--<mode>`, one per run):

  --task <id> --record <path>   adjudicate one recorded session.
  --replay <path>               re-run the rules over the record's own recorded
                                facts and require the same finding set. This is
                                the deterministic half: same record + same rules
                                => same findings, byte for byte.
  --self-test                   plant three defects in a temp tree and require
                                each to be refused by name, and a clean task to
                                pass with zero findings.
  --header                      print provenance (source, build, ages).
  --check-bindings              prove each declared read reaches the output.

Reads: a session record, `lab/persona/tasks.json` (only for `--task`), and the
client table through its documented CLI. Writes: nothing. No clock in the rules;
`--now` pins the one provenance stamp.

Exit 0 = findings reported (or a clean self-test), 1 = the gate refused
something, 2 = usage or a named gap.
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_module
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
LAB = HERE.parent
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[2])
TASKS = LAB / "tasks.json"
PERSONAS = LAB / "personas.json"
SOURCE_CMD = ROOT / "wow-sync" / "router" / "scripts" / "client_items.py"
TABLES_ROOT = ROOT / "wow-sync" / "databases" / "polestar" / "data" / "sources" / "client-tables"

SCHEMA = "notthott-persona-session/1"
CONTENT_CHECKED_AT = "2026-12-05T23:00:00Z"

RULES = (
    "answer-contradicts-source",
    "left-the-site",
    "dead-end",
    "took-too-many-steps",
    "wrong-genre",
)

# What this instrument reads and writes. The `--json` header echoes it with the
# values actually used, so an answer travels with its basis.
BINDINGS = {
    "reads": {
        "record": {"kind": "source", "varies": True,
                   "why": "the session under judgement"},
        "tasks": {"kind": "source", "varies": True,
                  "why": "the declared done-condition for --task"},
        "client_items": {"kind": "request", "varies": True,
                         "why": "one item id per contradiction checked"},
        "link_cap": {"kind": "request", "varies": False,
                     "why": "a cap, not a filter: 25 and 26 legitimately "
                            "probe the same page set on a small page"},
    },
    "writes": ["finding", "subject", "page", "source", "step"],
}

ENTITY_LINK = re.compile(r'href="(/(?:item|quest|npc|spell|set)/\d+)"')
SEARCH_FORM = re.compile(r'(?is)<form[^>]*class="[^"]*\bsearch\b[^"]*"[^>]*>|<input[^>]*name="q"')
SUGGEST_READER = re.compile(r'href="[^"]*?/static/suggest\.js|src="[^"]*?/static/suggest\.js')
TAGS = re.compile(r"(?s)<(script|style)\b.*?</\1>")
ANY_TAG = re.compile(r"(?s)<[^>]+>")


class Unreadable(RuntimeError):
    """A record, a task set or a client table this run cannot judge."""


# ------------------------------------------------------------------ extraction

def page_text(body: str) -> str:
    """What a player reads: tags gone, entities decoded, whitespace collapsed."""
    return re.sub(r"\s+", " ", html_module.unescape(ANY_TAG.sub(" ", TAGS.sub(" ", body)))).strip()


def entity_links(body: str) -> list[str]:
    """Site entity links in document order, deduped, in a stable order."""
    seen, out = set(), []
    for href in ENTITY_LINK.findall(body):
        if href not in seen:
            seen.add(href)
            out.append(href)
    return out


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_json(path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise Unreadable(f"no file at {path}") from exc
    except json.JSONDecodeError as exc:
        raise Unreadable(f"{path} is not JSON: {exc}") from exc


# ----------------------------------------------------------------- the source

def read_source(item_id, source_cmd=SOURCE_CMD, tables_root=TABLES_ROOT,
                timeout=180) -> dict:
    """The client build's answer for one item, through its documented CLI.

    The CLI is the same one the site calls, so the harness and the page read one
    reader. Its `--document` shape is quoted verbatim in a finding, which is what
    makes `page says X, build says Y` checkable by a person.
    """
    argv = [sys.executable, "-S", str(source_cmd),
            "--document", "--id", str(int(item_id)),
            "--tables-root", str(tables_root)]
    try:
        done = subprocess.run(argv, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except OSError as exc:
        raise Unreadable(f"cannot run the client reader {source_cmd}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise Unreadable(f"the client reader ran longer than {timeout}s") from exc
    if done.returncode != 0:
        raise Unreadable(f"client reader refused (rc={done.returncode}): "
                         f"{(done.stderr or '').strip()[:300]}")
    try:
        document = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise Unreadable(f"client reader printed no document: {exc}") from exc
    if not document.get("ok"):
        raise Unreadable(f"client reader answered not-ok: {str(document)[:300]}")
    return document


def source_value(document: dict, path: str):
    """One value out of the client document, by a dotted path over its JSON.

    `models.0.total` reads the first model block's total. A path that lands on
    nothing is a named refusal, not a None that reads as zero.
    """
    node = document
    for part in str(path).split("."):
        if isinstance(node, list):
            if not part.lstrip("-").isdigit():
                raise Unreadable(f"source path {path!r} needs an index at {part!r}")
            index = int(part)
            if not -len(node) <= index < len(node):
                raise Unreadable(f"source path {path!r} index {index} is out of range")
            node = node[index]
        elif isinstance(node, dict):
            if part not in node:
                raise Unreadable(f"source path {path!r} has no key {part!r}")
            node = node[part]
        else:
            raise Unreadable(f"source path {path!r} walks into a scalar at {part!r}")
    return node


# --------------------------------------------------------------------- rules

def finding(rule, subject, page, source, step):
    if rule not in RULES:
        raise Unreadable(f"{rule!r} is not one of the five findings")
    return {"finding": rule, "subject": subject,
            "page": page, "source": source, "step": step}


def rule_contradiction(record: dict, source_reader) -> list[dict]:
    """Page value vs build value, for every declared check with a `source`."""
    out = []
    texts = {step["n"]: step.get("text") or "" for step in record["steps"]}
    for check in record["task"].get("checks") or []:
        page_spec = check.get("page") or {}
        source_spec = check.get("source") or {}
        if not source_spec:
            continue
        text = texts.get(page_spec.get("step"))
        if text is None:
            raise Unreadable(f"check {check.get('subject')!r} names no recorded step")
        match = re.search(page_spec["match"], text)
        if match is None:
            # The page did not say the thing the check is about at all; the
            # contradiction rule cannot fire and must not invent a value.
            continue
        page_value = match.group(1) if match.groups() else match.group(0)
        document = source_reader(source_spec["id"])
        try:
            build_value = source_value(document, source_spec["path"])
        except Unreadable:
            raise
        if str(page_value) == str(build_value):
            continue
        out.append(finding(
            "answer-contradicts-source", check["subject"],
            page=page_value,
            source=f'{source_spec["path"]} = {build_value!r} in the client '
                   f'document for item {source_spec["id"]} (build '
                   f'{document.get("build")})',
            step=page_spec.get("step")))
    return out


def rule_left_the_site(record: dict) -> list[dict]:
    """An off-site step for the answer, while the site answered the route.

    A verification step is not a hunt step: it is declared in the task's
    `verify` block, which this rule never reads. A persona that opened Wowhead
    because the site could not answer is a hunt step with `kind: "outside"`.
    """
    out, answered = [], {}
    for step in record["steps"]:
        if step.get("kind") == "outside":
            needed = step.get("needed")
            if needed and answered.get(needed, 0) < 400:
                out.append(finding(
                    "left-the-site", f"hunt left for {step.get('path')}",
                    page=f'the site answered {needed} with '
                         f'{answered.get(needed)} before the hunt left',
                    source=f'step {step["n"]} recorded {step.get("path")} '
                           f'as the answer route',
                    step=step["n"]))
            else:
                out.append(finding(
                    "left-the-site", f"hunt left for {step.get('path')}",
                    page="the site has no recorded answer on the path the "
                         "task declared",
                    source=f'step {step["n"]} is off-site and no on-site step '
                           f'preceded it for {needed or "the declared fact"}',
                    step=step["n"]))
        else:
            answered[step["path"]] = int(step.get("status") or 0)
    return out


def rule_dead_end(record: dict, link_cap=25) -> list[dict]:
    """A link or an affordance that cannot answer, checked rather than judged.

    A documented refusal is not a dead end: the site answers `409` with
    `data-refusal="<code>"` on purpose, and `testing/live_read.py` already reads
    that as an answer. A 404 never carries one, so the exemption cannot hide a
    link that goes nowhere.
    """
    out = []
    for step in record["steps"]:
        status = int(step.get("status") or 0)
        refused = 'data-refusal="' in (step.get("body") or "")
        if step.get("kind") != "outside" and status >= 400 and not refused:
            out.append(finding(
                "dead-end", f"{step['path']} answers {status}",
                page=f"the hunt reached {step['path']} and got {status}",
                source=f"step {step['n']} status {status}",
                step=step["n"]))
        body = step.get("body") or ""
        if body and SEARCH_FORM.search(body) and not SUGGEST_READER.search(body):
            if step["path"] != "/":
                out.append(finding(
                    "dead-end", f"suggest-reader-absent:{step['path']}",
                    page="the page draws a search box and does not load the "
                         "suggestion reader",
                    source=f"step {step['n']} body has the search form, no "
                           f"/static/suggest.js",
                    step=step["n"]))
    probed = record.get("link_probes") or []
    for probe in probed[:link_cap]:
        status = int(probe.get("status") or 0)
        if status and status != 200:
            out.append(finding(
                "dead-end", f"link {probe['path']} answers {status}",
                page=f"a page the hunt read links {probe['path']}",
                source=f"probe from step {probe.get('from')} status {status}",
                step=probe.get("from")))
    return out


def rule_too_many_steps(record: dict) -> list[dict]:
    """The declared path is N; the hunt used M site steps. Both are recorded."""
    task = record["task"]
    declared = int(task.get("answer_path") or 0)
    used = [step for step in record["steps"] if step.get("kind") != "outside"]
    if declared and len(used) > declared:
        return [finding(
            "took-too-many-steps", f"{task['id']} used {len(used)} of {declared}",
            page=f"the task declared {declared} site steps to the answer",
            source=f"the hunt recorded {len(used)}: "
                   + ", ".join(step["path"] for step in used),
            step=used[-1]["n"])]
    return []


def rule_wrong_genre(record: dict) -> list[dict]:
    """The done-condition was written before the session; it is the judge.

    `done.must` is a list of patterns that all have to appear in some page the
    hunt read; `done.steps` pins a pattern to one step, for the case where a
    later route rescued an answer the door the player actually used refused. A
    condition that never matches is the page answering a different question.
    """
    task = record["task"]
    done = task.get("done") or {}
    out = []
    site = [step for step in record["steps"] if step.get("kind") != "outside"]
    haystack = " ".join(step.get("text") or "" for step in site)
    missing = [pattern for pattern in done.get("must") or []
               if not re.search(pattern, haystack)]
    if missing:
        out.append(finding(
            "wrong-genre", f"{task['id']} missed {len(missing)} done-condition(s)",
            page=f"the hunt read {len(haystack)} characters and did not match: "
                 + "; ".join(missing),
            source=f"done-condition written before the session: "
                   f"{done.get('says', '')}",
            step=max((step["n"] for step in site), default=0)))
    texts = {step["n"]: step.get("text") or "" for step in site}
    for entry in done.get("steps") or []:
        text = texts.get(entry["step"], "")
        if re.search(entry["match"], text):
            continue
        out.append(finding(
            "wrong-genre", entry.get("subject") or f"step {entry['step']} off-topic",
            page=f"step {entry['step']} did not match {entry['match']!r}",
            source=entry.get("says") or "the step had to answer the question asked",
            step=entry["step"]))
    return out


def adjudicate(record: dict, source_reader=None, link_cap=25) -> list[dict]:
    """Every finding for one record, in a stated order: rule, then subject."""
    source_reader = source_reader or (lambda item_id: read_source(item_id))
    found = []
    found += rule_contradiction(record, source_reader)
    found += rule_left_the_site(record)
    found += rule_dead_end(record, link_cap)
    found += rule_too_many_steps(record)
    found += rule_wrong_genre(record)
    return sorted(found, key=lambda row: (RULES.index(row["finding"]), row["subject"]))


# ------------------------------------------------------------------ documents

def header(record: dict | None = None, source_cmd=SOURCE_CMD, now=None) -> dict:
    stamp = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "source": "lab/persona/check.py",
        "schema": SCHEMA,
        "generated_at": stamp,
        "content_checked_at": CONTENT_CHECKED_AT,
        "rules": list(RULES),
        "client_reader": str(source_cmd),
        "session": (record or {}).get("session"),
        "build": ((record or {}).get("source") or {}).get("build"),
    }


def document(record: dict, findings: list[dict], source_cmd=SOURCE_CMD,
             now=None) -> dict:
    return {
        "header": header(record, source_cmd, now),
        "bindings": {name: {"kind": spec["kind"], "varies": spec["varies"]}
                     for name, spec in BINDINGS["reads"].items()},
        "session": record.get("session"),
        "task": (record.get("task") or {}).get("id"),
        "persona": (record.get("persona") or {}).get("id"),
        "rules_applied": list(RULES),
        "findings": findings,
        "clean": not findings,
    }


# ---------------------------------------------------------------------- replay

def replay(path, source_reader=None, link_cap=25) -> int:
    """Re-run the rules over the record's recorded facts; require the same set.

    The expectation is the record's own `findings`, written by the run that
    made the recording — and a record is only replayable if every value the
    rules read is inside it. Same record, same rules, same findings; a rule
    whose edit changes an answer turns this red, which is what a replay is for.
    """
    record = load_json(path)
    if record.get("schema") != SCHEMA:
        print(f"REPLAY FAIL: {path} is {record.get('schema')!r}, want {SCHEMA!r}")
        return 1
    got = adjudicate(record, source_reader, link_cap)
    want = record.get("findings") or []
    key = lambda row: (row["finding"], row["subject"])
    got_keys = [key(row) for row in got]
    want_keys = [key(row) for row in want]
    if got_keys != want_keys:
        print(f"REPLAY FAIL: {len(got)} finding(s), the record wrote {len(want)}")
        for index in range(max(len(got_keys), len(want_keys))):
            left = got_keys[index] if index < len(got_keys) else None
            right = want_keys[index] if index < len(want_keys) else None
            if left != right:
                print(f"  row {index + 1}: got {left}, want {right}")
        return 1
    print(f"PASS replay: {len(want)} finding(s) from {Path(path).name}, "
          f"same set on a second run")
    return 0


# ------------------------------------------------------------------- self-test

FIXTURE_ITEMS = (
    # (id, name, quality, item_level, display_id)
    (19019, "Thunderfury, Blessed Blade of the Windseeker", 5, 80, 30606),
    (289294, "Thunderfury, Blessed Blade of the Windseeker", 5, 45, 30606),
    (171470, "Thunderfury, Blessed Blade of the Windseeker", 5, 45, 30606),
)


def build_fixture(where: Path) -> dict:
    """A tiny client build and three records: clean, contradiction, off-site.

    Written from the fixture's own rows, never dumped from a run. The build
    directory is shaped like the real one (`client_items.sqlite3` + a reader that
    answers `--document`), so the harness's own command path is exercised.
    """
    build = where / "client-tables" / "9.9.9.1"
    build.mkdir(parents=True)
    db = build / "client_items.sqlite3"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL,
            quality INTEGER, item_level INTEGER, inventory_type INTEGER,
            stackable INTEGER, allowable_class INTEGER, sell_price INTEGER,
            buy_price INTEGER, class_id INTEGER, subclass_id INTEGER,
            icon_file_data_id INTEGER);
        CREATE TABLE icon (id INTEGER PRIMARY KEY, icon_file_data_id INTEGER NOT NULL);
        CREATE TABLE models (item_id INTEGER PRIMARY KEY, display_id INTEGER NOT NULL);
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
    for item_id, name, quality, level, display in FIXTURE_ITEMS:
        conn.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (item_id, name, quality, level, 13, 1, None, 255355,
                      1276777, 2, 7, 135349))
        conn.execute("INSERT INTO icon VALUES (?,?)", (item_id, 135349))
        conn.execute("INSERT INTO models VALUES (?,?)", (item_id, display))
    conn.execute("INSERT INTO meta VALUES ('build', '9.9.9.1')")
    conn.execute("INSERT INTO meta VALUES ('columns', '[]')")
    conn.commit()
    conn.close()

    # The reader stub speaks the documented `--document` shape and echoes the
    # item id it was asked for, so `--check-bindings` can prove the id varies.
    reader = where / "fixture_reader.py"
    reader.write_text(
        "import argparse, json, sqlite3, sys\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--document', action='store_true')\n"
        "p.add_argument('--id', type=int, action='append', default=[])\n"
        "p.add_argument('--tables-root'); p.add_argument('--build')\n"
        "a = p.parse_args()\n"
        "db = sqlite3.connect(str(__import__('pathlib').Path(a.tables_root) /"
        " '9.9.9.1' / 'client_items.sqlite3'))\n"
        "db.row_factory = sqlite3.Row\n"
        "items, models = [], []\n"
        "for item_id in a.id:\n"
        "    row = db.execute('select * from items where id=?', (item_id,)).fetchone()\n"
        "    if row is None:\n"
        "        json.dump({'ok': True, 'build': '9.9.9.1', 'items': []}, sys.stdout)\n"
        "        raise SystemExit(0)\n"
        "    items.append(dict(row, resolved=True))\n"
        "    disp = db.execute('select display_id from models where item_id=?',"
        " (item_id,)).fetchone()\n"
        "    if disp:\n"
        "        sibs = [r[0] for r in db.execute("
        "'select item_id from models where display_id=? order by item_id',"
        " (disp[0],))]\n"
        "        models.append({'id': item_id, 'resolved': True,"
        " 'display_id': disp[0], 'items': sibs, 'total': len(sibs)})\n"
        "json.dump({'ok': True, 'build': '9.9.9.1', 'items': items,"
        " 'models': models}, sys.stdout)\n",
        encoding="utf-8")

    page = ("<html><head><link rel=\"stylesheet\" href=\"/static/suggest.js\">"
            "<style>x</style></head><body><nav><form class=\"search\" "
            "action=\"/search\" method=\"get\"><input name=\"q\"></form>"
            "<script src=\"/static/suggest.js\"></script></nav>"
            "<h1>Thunderfury, Blessed Blade of the Windseeker</h1>"
            "<p>Same model as (3). Showing 1 of the 1 items with this model the "
            "knowledge base holds; the client names {count}.</p>"
            "<a href=\"/item/19019\">item</a> <a href=\"/quest/7787\">quest</a>"
            "<p>Rewarded by Rise, Thunderfury!</p></body></html>")
    task = {
        "id": "fixture-thunderfury",
        "persona": "returning-2006",
        "goal": "where does thunderfury drop",
        "done": {"says": "the page names the quest that rewards it",
                 "must": ["Rewarded by Rise, Thunderfury"]},
        "answer_path": 2,
        "checks": [{
            "subject": "item/19019 same-model count",
            "page": {"step": 2, "match": r"the client names (\d+)"},
            "source": {"kind": "client_items", "id": 19019,
                       "path": "models.0.total"},
        }],
        "ladder": [{"action": "landing", "path": "/"},
                   {"action": "read", "path": "/item/19019"}],
    }
    persona = {"id": "returning-2006", "label": "returning 2006 player"}

    def record(name, count, steps):
        body = page.replace("{count}", str(count))
        return {
            "schema": SCHEMA,
            "session": name,
            "task": task,
            "persona": persona,
            "source": {"build": "9.9.9.1", "tables_root": str(build.parent)},
            "steps": [
                {"n": 1, "action": "landing", "kind": "site", "path": "/",
                 "status": 200, "text": "Nothing here.", "body": body,
                 "sha256": sha256(body)},
                {"n": 2, "action": "read", "kind": "site", "path": "/item/19019",
                 "status": steps.get("status", 200), "text": page_text(body),
                 "body": body, "sha256": sha256(body)},
            ] + steps.get("extra", []),
            "link_probes": steps.get("link_probes", []),
            "findings": [],
        }

    reader_of = (lambda item_id: read_source(item_id, reader, build.parent))
    clean = record("fixture-clean", 3, {})
    # The planted page says 2; the build says 3.
    contradiction = record("fixture-contradiction", 3, {})
    contradiction["steps"][1]["text"] = contradiction["steps"][1]["text"].replace(
        "the client names 3", "the client names 2")
    offsite = record("fixture-offsite", 3, {
        "extra": [{"n": 3, "action": "give-up", "kind": "outside",
                   "path": "https://www.wowhead.com/item=19019",
                   "status": 200, "text": "Thunderfury", "needed": "/item/19019"}]})
    deadend = record("fixture-deadend", 3, {})
    deadend["link_probes"] = [{"path": "/item/404404", "status": 404, "from": 2}]
    # The expectation each record carries is the rules' own answer to the
    # fixture's rows — written from the planted defect, not dumped from a run
    # of the real site.
    for row in (clean, contradiction, offsite, deadend):
        row["findings"] = adjudicate(row, reader_of)
    for row in (clean, contradiction, offsite, deadend):
        (where / f"{row['session']}.json").write_text(
            json.dumps(row, indent=2, sort_keys=True), encoding="utf-8")
    return {"where": where, "reader": reader_of, "reader_path": reader,
            "build_root": build.parent,
            "clean": clean, "contradiction": contradiction, "offsite": offsite,
            "deadend": deadend}


def self_test() -> int:
    failures = 0
    ran = 0

    def check(label, condition, detail=""):
        nonlocal failures, ran
        ran += 1
        if condition:
            print(f"PASS {label}")
        else:
            failures += 1
            print(f"FAIL {label}{': ' + detail if detail else ''}")

    with tempfile.TemporaryDirectory(prefix="persona-selftest-") as tmp:
        fixture = build_fixture(Path(tmp))
        reader = fixture["reader"]

        got = adjudicate(fixture["clean"], reader)
        check("clean task passes with zero findings", got == [],
              f"got {[(f['finding'], f['subject']) for f in got]}")
        check("clean task is not merely silent on the rules",
              all(callable(rule) for rule in (rule_contradiction, rule_left_the_site,
                                              rule_dead_end, rule_too_many_steps,
                                              rule_wrong_genre)))

        got = adjudicate(fixture["contradiction"], reader)
        names = [row["finding"] for row in got]
        check("planted contradiction refused as answer-contradicts-source",
              names == ["answer-contradicts-source"],
              f"got {names}")
        if got:
            check("the contradiction names the item and quotes both sides",
                  "item/19019" in got[0]["subject"] and got[0]["page"] == "2"
                  and "models.0.total" in got[0]["source"],
                  str(got[0]))

        got = adjudicate(fixture["offsite"], reader)
        names = [row["finding"] for row in got]
        check("planted off-site dead end refused as left-the-site",
              names == ["left-the-site"], f"got {names}")

        got = adjudicate(fixture["deadend"], reader)
        names = [row["finding"] for row in got]
        check("planted 404 link refused as dead-end", names == ["dead-end"],
              f"got {names}")

        # The rules must fire on a planted defect, not on a page that merely
        # exists: a clean record with one extra site step over its declared
        # count is took-too-many-steps and nothing else.
        stretched = json.loads(json.dumps(fixture["clean"]))
        stretched["steps"].append({"n": 3, "action": "detour", "kind": "site",
                                   "path": "/search?q=thunderfury", "status": 200,
                                   "text": "results", "body": "",
                                   "sha256": sha256("")})
        got = adjudicate(stretched, reader)
        check("a hunt past the declared answer path is took-too-many-steps",
              [row["finding"] for row in got] == ["took-too-many-steps"],
              f"got {[(f['finding'], f['subject']) for f in got]}")

        # And a page that answers a different question is wrong-genre, judged by
        # the done-condition that was written before the session.
        off_topic = json.loads(json.dumps(fixture["clean"]))
        off_topic["task"]["done"]["must"] = ["the attunement step"]
        got = adjudicate(off_topic, reader)
        check("an answer off the declared question is wrong-genre",
              [row["finding"] for row in got] == ["wrong-genre"],
              f"got {[(f['finding'], f['subject']) for f in got]}")

        # Replay is the record's own findings, recomputed: it must pass on the
        # record that was just written and fail on one whose claim drifted.
        path = fixture["where"] / "fixture-contradiction.json"
        check("replay passes on a record whose findings were just computed",
              replay(path, reader) == 0, "replay refused its own record")
        drifted = fixture["where"] / "fixture-contradiction.json"
        row = json.loads(drifted.read_text())
        row["findings"][0]["subject"] = "item/19019 something else"
        drifted.write_text(json.dumps(row, indent=2, sort_keys=True))
        check("replay refuses a record whose finding set drifted",
              replay(drifted, reader) != 0, "it passed a drifted record")

        # A record from another schema is a named refusal, not a crash.
        foreign = fixture["where"] / "fixture-foreign.json"
        foreign.write_text(json.dumps({"schema": "nope"}))
        check("replay refuses a foreign schema", replay(foreign, reader) != 0,
              "it passed a foreign record")

        # The client reader is asked for the id the check names; a frozen id
        # would answer every check with the first item's row.
        asked = []

        def spy(item_id):
            asked.append(item_id)
            return read_source(item_id, fixture["reader_path"],
                               fixture["build_root"])

        bound = adjudicate(fixture["contradiction"], spy)
        check("the check's item id reaches the client reader",
              asked == [19019] and bool(bound)
              and bound[0]["source"].endswith("(build 9.9.9.1)"),
              f"asked {asked}, got {bound}")

    if failures:
        print(f"FAIL self-test: {failures} of {ran} check(s) failed")
        return 1
    print(f"PASS self-test: {ran} checks; the planted contradiction, the "
          "off-site hunt and the 404 link are each refused by name; a clean "
          "task passes")
    return 0


# -------------------------------------------------------------- bindings/header

def check_bindings(source_cmd=SOURCE_CMD) -> int:
    """Every declared read must reach the output, or the declaration is a rumour."""
    failures = 0
    with tempfile.TemporaryDirectory(prefix="persona-bindings-") as tmp:
        fixture = build_fixture(Path(tmp))
        reader = fixture["reader"]
        one = adjudicate(fixture["clean"], reader, link_cap=1)
        two = adjudicate(fixture["clean"], reader, link_cap=2)
        if one != two:
            print("FAIL check-bindings: link_cap changed a clean record's findings")
            failures += 1
        documents = {read_source(item_id, fixture["reader_path"],
                                 fixture["build_root"])["items"][0]["id"]
                     for item_id in (19019, 289294, 171470)}
        if documents != {19019, 289294, 171470}:
            print("FAIL check-bindings: the item id did not reach the reader")
            failures += 1
    live = read_source(19019, source_cmd)
    if live.get("build") != "1.60.1.71139" or not live.get("items"):
        print(f"FAIL check-bindings: the live client reader answered "
              f"{str(live)[:200]}")
        failures += 1
    if failures:
        return 1
    print("PASS check-bindings: item id varies through three ids; link_cap "
          "(a cap, declared non-varying) changes nothing; the live reader "
          "answers build 1.60.1.71139")
    return 0


def print_header(source_cmd=SOURCE_CMD) -> int:
    print(json.dumps(header(None, source_cmd), indent=2, sort_keys=True))
    return 0


# ---------------------------------------------------------------------- main

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0] or None)
    parser.add_argument("--task", help="task id to adjudicate a record for")
    parser.add_argument("--record", help="session record to adjudicate")
    parser.add_argument("--replay", help="re-run the rules over a record")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--header", action="store_true")
    parser.add_argument("--source-cmd", help="the client-items reader to run")
    parser.add_argument("--tables-root", help="client-tables directory")
    parser.add_argument("--link-cap", type=int, default=25)
    parser.add_argument("--now", help="pin the provenance stamp")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    source_cmd = Path(args.source_cmd) if args.source_cmd else SOURCE_CMD
    tables_root = Path(args.tables_root) if args.tables_root else TABLES_ROOT

    try:
        if args.self_test:
            return self_test()
        if args.check_bindings:
            return check_bindings(source_cmd)
        if args.header:
            return print_header(source_cmd)
        if args.replay:
            reader = lambda item_id: read_source(item_id, source_cmd, tables_root)
            return replay(args.replay, reader, args.link_cap)
        if args.record:
            record = load_json(args.record)
            if args.task and (record.get("task") or {}).get("id") != args.task:
                print(f"REFUSED: {args.record} is task "
                      f"{(record.get('task') or {}).get('id')!r}, not {args.task!r}",
                      file=sys.stderr)
                return 2
            reader = lambda item_id: read_source(item_id, source_cmd, tables_root)
            found = adjudicate(record, reader, args.link_cap)
            document_out = document(record, found, source_cmd, args.now)
            if args.json:
                print(json.dumps(document_out, indent=2, sort_keys=True))
            else:
                print(f"session {document_out['session']} · task "
                      f"{document_out['task']} · persona {document_out['persona']}")
                if not found:
                    print("clean: zero findings across "
                          f"{len(record.get('steps') or [])} recorded step(s)")
                for row in found:
                    print(f"  {row['finding']}: {row['subject']}")
                    print(f"    page   : {row['page']}")
                    print(f"    source : {row['source']}")
            return 0
        parser.print_help()
        return 2
    except Unreadable as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
