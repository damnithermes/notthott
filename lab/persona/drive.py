#!/usr/bin/env python3
"""drive.py — the player: a persona with a goal drives the site and records the hunt.

Not a route prober. A prober asks "does this route answer". A player asks "where
does Thunderfury come from", types into the box, follows what it offers, reads
the page, and when the page does not answer, goes somewhere else. Every step is
recorded, so the path — not the mood — is what closes a card.

Three modes:

  --task <id> --base <url> --out <file>   play one task and write the record.
  --replay <file> --base <url>            re-drive a recorded path and require
                                          the same finding set.
  --list                                  the personas and their tasks.

The ladder a task declares is the path a player would take, written down before
any session runs: landing → type → click → read → follow. A step with
`kind: "outside"` is the persona giving up and opening Wowhead; the adjudicator
reads it as `left-the-site` when the site had the answer. Verification against
the client build is not a ladder step and never counts as leaving — it is the
research half, run by `check.py`.

Reads: the site over HTTP, `personas.json`, `tasks.json`, the client table via
its documented reader. Writes: one session record (`--out`) and nothing else.
No clock in the logic; `started_at` is provenance and is never compared.

Exit 0 = record written (findings or not), 1 = the replay drifted, 2 = usage, a
named gap, or an unreachable site.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
LAB = HERE.parent
ROOT = Path(os.environ.get("NOTTHOTT_HOME") or HERE.parents[2])
TASKS = LAB / "tasks.json"
PERSONAS = LAB / "personas.json"
DEFAULT_BASE = "http://127.0.0.1:8080"

sys.path.insert(0, str(LAB))
import check  # noqa: E402  — the adjudicator, beside the player

SCHEMA = check.SCHEMA


class Unreachable(RuntimeError):
    """The site (or a file) could not be read, and no record may be invented."""


def fetch(base: str, path: str, timeout=20) -> tuple[int, str]:
    """GET one path. A 4xx/5xx is a recorded status, not an exception."""
    url = path if path.startswith(("http://", "https://")) else base.rstrip("/") + path
    request = urllib.request.Request(url, headers={"User-Agent": "notthott-persona/1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.status, response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        charset = exc.headers.get_content_charset() if exc.headers else None
        return exc.code, exc.read().decode(charset or "utf-8", "replace")
    except urllib.error.URLError as exc:
        raise Unreachable(f"cannot reach {url}: {exc.reason}") from exc


def load_tasks() -> dict:
    return check.load_json(TASKS)


def task_index() -> dict:
    return {task["id"]: task for task in load_tasks().get("tasks") or []}


def persona_index() -> dict:
    return {row["id"]: row for row in check.load_json(PERSONAS).get("personas") or []}


def step_record(n: int, action: str, path: str, kind: str, status: int,
                body: str) -> dict:
    """One recorded step: what was asked, what answered, what a player read."""
    step = {
        "n": n,
        "action": action,
        "kind": kind,
        "path": path,
        "status": int(status),
        "body": body,
        "text": check.page_text(body) if body else "",
        "links": check.entity_links(body) if body else [],
        "sha256": check.sha256(body) if body else "",
    }
    if body.lstrip().startswith(("{", "[")):
        try:
            step["json"] = json.loads(body)
        except json.JSONDecodeError:
            pass
    return step


def play(task: dict, persona: dict, base: str, link_probe=25, timeout=20) -> dict:
    """Walk the task's declared ladder against `base`, recording every step."""
    steps = []
    for index, entry in enumerate(task.get("ladder") or [], start=1):
        path = entry["path"]
        status, body = fetch(base, path, timeout)
        step = step_record(index, entry["action"], path,
                           entry.get("kind", "site"), status, body)
        if entry.get("needed"):
            step["needed"] = entry["needed"]
        if entry.get("note"):
            step["note"] = entry["note"]
        steps.append(step)

    probes = []
    seen = set()
    for step in steps:
        if step["kind"] == "outside":
            continue
        for link in step["links"]:
            if link in seen or len(probes) >= link_probe:
                continue
            seen.add(link)
            status, _ = fetch(base, link, timeout)
            probes.append({"path": link, "status": status, "from": step["n"]})

    return {
        "schema": SCHEMA,
        "session": f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')}-"
                   f"{persona['id']}-{task['id']}",
        "task": task,
        "persona": {"id": persona["id"], "label": persona.get("label"),
                    "vocabulary": persona.get("vocabulary")},
        "base": base,
        "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "steps": steps,
        "link_probes": probes,
        "findings": [],
    }


def adjudicate_record(record: dict, source_cmd=None, tables_root=None) -> dict:
    """Run the five rules and stamp the build the client reader answered with."""
    seen = {}

    def reader(item_id):
        document = check.read_source(
            item_id,
            Path(source_cmd) if source_cmd else check.SOURCE_CMD,
            Path(tables_root) if tables_root else check.TABLES_ROOT)
        seen[document.get("build")] = True
        return document

    record["findings"] = check.adjudicate(record, reader)
    record["source"] = {
        "kind": "client_items",
        "build": next(iter(seen), None),
        "reader": str(source_cmd or check.SOURCE_CMD),
    }
    record["done"] = {
        "ok": not record["findings"],
        "missed": [row["subject"] for row in record["findings"]],
    }
    return record


def write(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def replay_file(path: Path, base: str, link_probe=25, timeout=20) -> int:
    """Re-drive the recorded path against `base`; require the same finding set."""
    record = check.load_json(path)
    if record.get("schema") != SCHEMA:
        print(f"REPLAY FAIL: {path} is {record.get('schema')!r}, want {SCHEMA!r}")
        return 1
    redone = play(record["task"], record.get("persona") or {"id": "unknown"},
                  base, link_probe, timeout)
    redone["session"] = record["session"]
    redone = adjudicate_record(redone)
    key = lambda row: (row["finding"], row["subject"])
    got = [key(row) for row in redone["findings"]]
    want = [key(row) for row in record.get("findings") or []]
    if got != want:
        print(f"REPLAY FAIL: {len(got)} finding(s) on the re-drive, the record "
              f"wrote {len(want)}")
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                print(f"  row {index + 1}: got {left}, want {right}")
        return 1
    drifted = [step["path"] for step, old in zip(redone["steps"],
                                                 record.get("steps") or [])
               if step["sha256"] != old.get("sha256")]
    print(f"PASS replay: {len(want)} finding(s) reproduced on a second run; "
          f"{len(drifted)} page(s) changed since the record"
          + (f": {', '.join(drifted)}" if drifted else ""))
    return 0


def print_list() -> int:
    personas = persona_index()
    for task in load_tasks().get("tasks") or []:
        persona = personas.get(task.get("persona"), {})
        print(f"{task['id']:<32} {persona.get('label', task.get('persona')):<26} "
              f"{task['goal']}")
    return 0


def plan_task(task_id: str) -> int:
    """The same ladder as a browser script, for the half a person plays by hand."""
    task = task_index().get(task_id)
    if task is None:
        print(f"REFUSED: no task {task_id!r}", file=sys.stderr)
        return 2
    print(f"# task {task['id']} — {task['goal']}")
    print(f"# done: {(task.get('done') or {}).get('says')}")
    for index, entry in enumerate(task.get("ladder") or [], start=1):
        print(f"{index}. {entry['action']:<10} {entry['path']}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0] or None)
    parser.add_argument("--task", help="task id to play")
    parser.add_argument("--base", default=DEFAULT_BASE, help="site base URL")
    parser.add_argument("--out", help="write the session record here")
    parser.add_argument("--replay", help="re-drive a recorded session")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--plan", help="print a task's ladder for browser play")
    parser.add_argument("--link-probe", type=int, default=25)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--source-cmd", help="the client-items reader to run")
    parser.add_argument("--tables-root", help="client-tables directory")
    args = parser.parse_args(argv)

    try:
        if args.list:
            return print_list()
        if args.plan:
            return plan_task(args.plan)
        if args.replay:
            return replay_file(Path(args.replay), args.base, args.link_probe,
                               args.timeout)
        if args.task:
            task = task_index().get(args.task)
            if task is None:
                print(f"REFUSED: no task {args.task!r} in {TASKS.name}",
                      file=sys.stderr)
                return 2
            persona = persona_index().get(task.get("persona"))
            if persona is None:
                print(f"REFUSED: task names persona {task.get('persona')!r}, "
                      f"which {PERSONAS.name} does not hold", file=sys.stderr)
                return 2
            record = play(task, persona, args.base, args.link_probe, args.timeout)
            record = adjudicate_record(record, args.source_cmd, args.tables_root)
            if args.out:
                write(Path(args.out), record)
                print(f"recorded {record['session']} · {len(record['steps'])} "
                      f"step(s) · {len(record['findings'])} finding(s) -> "
                      f"{args.out}")
            for row in record["findings"]:
                print(f"  {row['finding']}: {row['subject']}")
                print(f"    page   : {row['page']}")
                print(f"    source : {row['source']}")
            if not record["findings"]:
                print("  clean: zero findings")
            return 0
        parser.print_help()
        return 2
    except (Unreachable, check.Unreadable) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
