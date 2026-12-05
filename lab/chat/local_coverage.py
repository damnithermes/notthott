#!/usr/bin/env python3
"""Ask every route the site serves, once, on this machine's own data.

This is the local test, not a gate: it reads the operator's real databases and
character folder, so its answers are not the committed fixture's answers and it
must never be wired into `testing/`. What it proves is narrower and still worth
having before DNS and a reverse proxy exist: each URL a visitor can reach
answers, and answers with the status its own contract names.

    python3 lab/chat/local_coverage.py                 # start a server on a free port
    python3 lab/chat/local_coverage.py --port 8825     # use one already running
    python3 lab/chat/local_coverage.py --json out.json

Exit codes: 0 every probe answered as its contract says, 1 at least one did not,
2 usage. A refusal (409, 404) is an answer: the row records it and only a status
outside the expected set fails the run.
"""
from __future__ import annotations

import argparse
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "wow-chat"
DB = ROOT / "wow-sync" / "databases"
READ_DB = DB / "recipes" / "wow-forever-db" / "wow_read.db"
GAME_DB = DB / "recipes" / "wow-forever-db" / "wow_forever.db"
CHARACTERS = DB / "characters"

OK = (200,)
REFUSAL = (200, 409)      # a page that may refuse honestly, with its own code
MISS = (404,)

# Every route `server.py` answers, with the status its contract allows and the
# data this host actually has. Characters and ids are read from the tree, not
# assumed: a probe that needs a character the operator never imported would
# report a defect that is really an empty folder.
PROBES = (
    ("/", OK, "the front door"),
    ("/healthz", OK, "liveness, no database"),
    ("/search?q=thunderfury", OK, "search hit"),
    ("/search?q=zzzqqq", OK, "search miss draws a page, not a 404"),
    ("/search?q=a", OK, "one character is below the floor"),
    ("/item/19019", OK, "item detail"),
    ("/item/19019/tooltip", OK, "hover fragment"),
    ("/item/999999999", MISS, "an id nobody has"),
    ("/quest/3371", OK, "quest detail"),
    ("/quest/999999999", MISS, "a quest id nobody has"),
    ("/npc/14322", OK, "npc detail"),
    ("/ask?q=item+19019", OK, "a line answered by the route it names"),
    ("/chat", OK, "the conversation column, empty"),
    ("/chat?t=item%2019019", OK, "one turn redrawn from its route"),
    ("/plan/leveling?level=43&faction=Alliance", OK, "route by level"),
    ("/plan/turnins?ids=3371,68", OK, "turn-in locations for named quests"),
    ("/plan", REFUSAL, "purse plan: refuses without a character, or on a stale book"),
    ("/plan?report=1", REFUSAL, "plan verdict"),
    ("/flips", REFUSAL, "per-craft margins"),
    ("/flip-scan", REFUSAL, "flip scan"),
    ("/vendor-watch", REFUSAL, "vendor watch"),
    ("/professions", REFUSAL, "which professions pay"),
    ("/character", MISS, "no slug"),
    ("/character/nobody-here", MISS, "a character nobody imported"),
    ("/upload", OK, "the dump screen"),
    ("/addon", OK, "install instructions"),
    ("/about", OK, "who runs this"),
    ("/about/portrait.png", OK, "the cached render"),
    ("/thanks", OK, "the credit ledger"),
    ("/static/style.css", OK, "the stylesheet"),
    ("/no-such-route", MISS, "a URL nobody serves"),
)


def character_facts():
    """(slug, race, professions) from the first imported character, or None."""
    if not CHARACTERS.is_dir():
        return None
    for folder in sorted(CHARACTERS.iterdir()):
        armory = next(iter(sorted(folder.glob("wow-armory-*.json"))), None)
        if armory is None:
            continue
        try:
            document = json.loads(armory.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        identity = document.get("identity") or {}
        professions = list((document.get("professions") or {}).keys())
        if identity.get("slug") and identity.get("race"):
            return identity["slug"], identity["race"], professions
    return None


def get(port, path, timeout=30):
    url = f"http://127.0.0.1:{port}{path}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except urllib.error.URLError as error:
        return None, str(error).encode()


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start_server(port):
    command = [sys.executable, str(MODULE / "server.py"), "--port", str(port),
               "--read-db", str(READ_DB), "--db", str(GAME_DB),
               "--character-dir", str(CHARACTERS)]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    for _ in range(60):
        status, _body = get(port, "/healthz", timeout=2)
        if status == 200:
            return process
        time.sleep(0.25)
    process.terminate()
    raise SystemExit("FAIL - the server did not answer /healthz within 15s")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, help="a server already running")
    parser.add_argument("--json", help="write the rows here")
    args = parser.parse_args(argv)

    probes = list(PROBES)
    facts = character_facts()
    if facts:
        slug, race, professions = facts
        query = (f"?character={slug}&race={race}"
                 f"&professions={','.join(professions[:2]) or 'None'}")
        probes += [
            (f"/character/{slug}", OK, "an imported character's page"),
            (f"/plan{query}", REFUSAL, "purse plan on a real character"),
            (f"/plan{query}&report=1", REFUSAL, "plan verdict on a real character"),
            (f"/flips{query}", REFUSAL, "per-craft margins on a real character"),
        ]
    else:
        print("note: no imported character found; the /character and purse probes are skipped")

    process = None
    port = args.port
    if port is None:
        port = free_port()
        process = start_server(port)

    try:
        rows, failures = [], 0
        for path, expected, why in probes:
            status, body = get(port, path)
            ok = status in expected
            failures += 0 if ok else 1
            rows.append({"path": path, "status": status, "bytes": len(body),
                         "expected": list(expected), "ok": ok, "why": why})
            mark = "ok  " if ok else "FAIL"
            print(f"{mark} {str(status):>4} {len(body):>7}B  {path:<52} {why}")

        # The icon and the avatar are discovered from the pages that draw them:
        # a probe that guessed an id would test the guess, not the route.
        status, body = get(port, "/item/19019")
        found = re.findall(rb'src="(/icon/[^"]+\.png)"', body)
        if found:
            path = found[0].decode()
            status, icon = get(port, path)
            ok = status == 200 and icon[:8] == b"\x89PNG\r\n\x1a\n"
            failures += 0 if ok else 1
            rows.append({"path": path, "status": status, "bytes": len(icon),
                         "expected": [200], "ok": ok, "why": "an item icon, PNG bytes"})
            print(f"{'ok  ' if ok else 'FAIL'} {str(status):>4} {len(icon):>7}B  "
                  f"{path:<52} an item icon, PNG bytes")
        else:
            print("note: the item page names no /icon/ image; icon probe skipped")

        if args.json:
            Path(args.json).write_text(json.dumps(rows, indent=1) + "\n",
                                       encoding="utf-8")
            print(f"wrote {args.json} ({len(rows)} probes)")
        passed = len(rows) - failures
        print(f"\n{passed}/{len(rows)} probes answered as their contract says")
        return 0 if failures == 0 else 1
    finally:
        if process is not None:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
