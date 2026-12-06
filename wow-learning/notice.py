#!/usr/bin/env python3
"""notice.py — the 404 queue's reader: the site's miss lines become candidates.

This module owns the second half of the 404 producer. The site cannot write a
file at request time (`wow-site/AGENTS.md`), so it writes one line to its own
log instead:

    notthott-miss: <space> <id> <verdict>

This reader turns those lines into the candidate records `promote.py` accepts,
and it is the only thing that appends a queue file (`snapshot/misses.json`):

    python3 wow-learning/notice.py --log /var/log/notthott.log --base-url https://…
    python3 wow-learning/promote.py --detections wow-learning/snapshot/misses.json --dry-run

What the reader refuses, by name, because each one is a way a miss becomes a
lie:

- an id that is not shaped like its space (`bad_line`) — raw text never becomes
  a key, so a visitor's sentence in a path cannot become a record;
- a verdict outside `ledger.PRODUCERS["404"]["verdicts"]` (`bad_verdict`) — a
  hand-written line may not invent one;
- one id seen with two verdicts (`verdict_split`) — the ladder is deterministic,
  so a split means two builds are in the log, and guessing is worse than
  stopping;
- a 404 request with no miss line beside it (`emitter_blind`) — the site is
  running a build without the emitter, and a reader that treats that as "no
  misses" would be blind and quiet at once.

Dedupe is on the id space plus the id, never the timestamp: two visitors who ask
for the same absent id are one record with a count of two. The count is the only
thing the producer counts; the key, the host count, the stamps and all five
predicates are the promoter's to derive.

The queue file is a queue, not a record: `snapshot/gaps.json` is written only by
`promote.py --file`, and a human runs that. This script writes nothing there.

Exit codes: 0 candidates (or none), 1 a refusal, 2 usage, 3 skipped (no log).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wow-learning"))

import ledger  # noqa: E402

QUEUE = ROOT / "wow-learning" / "snapshot" / "misses.json"
SCHEMA = "notthott-404-queue/1"
SPACES = ("item", "quest", "npc", "character")
ROUTES = {"item": "/item/{id}", "quest": "/quest/{id}", "npc": "/npc/{id}",
          "character": "/character/{id}"}
DEFAULT_URL = os.environ.get("NOTTHOTT_SITE_URL", "http://127.0.0.1:8080")

# The writer's vocabulary, mirrored. `miss.py` owns it; `testing/learning_gate.py`
# compares the two maps and fails on a drift, so this copy cannot rot silently.
CLOSURES = {
    "stale_read_model": {"action": "repair", "table_entry": "read_model_missing_id"},
    "recorded_source_gap": {"action": "refuse", "reason_code": "SOURCE_NOT_RECORDED"},
    "dead": {"action": "refuse", "reason_code": "CHARACTER_STATE_ABSENT"},
}

MISS = re.compile(r"^notthott-miss: (\S+) (\S+) (\S+)$")
ERROR = re.compile(r"^notthott-miss-error: (\S+) (\S+) (\S+)$")
ACCESS = re.compile(r'^notthott: \S+ "[A-Z]+ (/\S*) HTTP/[\d.]+" (\d{3}) ')
ID_SPACES = tuple(space for space in SPACES if space in ledger.ID_SHAPES)


class Refusal(Exception):
    """A named reason to stop rather than write a queue nobody can trust."""


def parse_line(line):
    """One log line → `("miss", space, id, verdict)`, `("error", …)` or None."""
    match = MISS.match(line)
    if match:
        return ("miss",) + match.groups()
    match = ERROR.match(line)
    if match:
        return ("error",) + match.groups()
    return None


def read_log(path):
    """Every line from the log, or a `log_absent` skip. Never the query text.

    `-` reads stdin, which is how an operator pipes `journalctl -o cat`. A
    missing file is a skip rather than a failure: the sync tick may run on a
    host where the site logs to the journal, and that is stated, not assumed.
    """
    if path == "-":
        return sys.stdin.read().splitlines()
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(str(source))
    return source.read_text(encoding="utf-8", errors="replace").splitlines()


def candidates(lines, base_url):
    """Turn the miss lines into deduped candidates, or raise a named refusal."""
    base = base_url.rstrip("/")
    if "://" not in base:
        raise Refusal(f"base_url: {base_url!r} is not an http(s) origin")
    seen, order, parsed, errors = {}, [], 0, 0
    answered_404 = 0
    for line in lines:
        parsed_line = parse_line(line)
        if parsed_line is None:
            match = ACCESS.match(line)
            if match and match.group(2) == "404":
                path = match.group(1)
                if any(path.startswith(f"/{space}/") for space in SPACES):
                    answered_404 += 1
            continue
        kind, space, ident = parsed_line[0], parsed_line[1], parsed_line[2]
        if kind == "error":
            errors += 1
            continue
        verdict = parsed_line[3]
        parsed += 1
        if space not in SPACES:
            raise Refusal(f"bad_line: {space!r} is not a 404 id space; the line "
                          f"carries nothing that can become a record")
        shape = ledger.ID_SHAPES[space]
        if not shape.match(ident):
            raise Refusal(f"bad_line: {ident!r} is not shaped like a {space} id; "
                          f"raw text never becomes a key")
        allowed = ledger.PRODUCERS["404"]["verdicts"]
        if verdict not in allowed:
            raise Refusal(f"bad_verdict: {verdict!r} is not one of {list(allowed)}")
        key = (space, ident)
        if key in seen:
            if seen[key]["verdict"] != verdict:
                raise Refusal(f"verdict_split: {space} {ident} was logged as both "
                              f"{seen[key]['verdict']!r} and {verdict!r}; two builds "
                              f"are writing this log")
            seen[key]["count"] += 1
            continue
        seen[key] = {
            "producer": "404",
            "verdict": verdict,
            "evidence": [{"kind": space, "id": ident,
                          "url": base + ROUTES[space].format(id=ident)}],
            "count": 1,
            # The citation is the fetched page the verdict rests on, so the
            # promoter can check `classified` against a URL it really read.
            "proposed_closure": dict(CLOSURES[verdict],
                                     citation=base + ROUTES[space].format(id=ident)),
        }
        order.append(key)
    if answered_404 > parsed:
        raise Refusal(f"emitter_blind: {answered_404} 404 request(s) on an id space "
                      f"and only {parsed} miss line(s); the site is running a build "
                      f"without the emitter")
    return [seen[key] for key in sorted(order)], parsed, errors


def document(rows, base_url):
    return {"schema": SCHEMA, "base_url": base_url.rstrip("/"),
            "detections": rows}


def self_test():
    """Planted defects for the reader; each must refuse by name."""
    failures = 0

    def check(name, condition, detail=""):
        nonlocal failures
        print(("PASS " if condition else "FAIL ") + name
              + (f" ({detail})" if detail and not condition else ""))
        failures += 0 if condition else 1

    log = [
        "notthott-miss: item 999999 recorded_source_gap",
        'notthott: 127.0.0.1 "GET /item/999999 HTTP/1.1" 404 -',
        "notthott-miss: item 999999 recorded_source_gap",
        'notthott: 127.0.0.1 "GET /item/999999 HTTP/1.1" 404 -',
        "notthott-miss: character nobody dead",
        'notthott: 127.0.0.1 "GET /character/nobody HTTP/1.1" 404 -',
    ]
    rows, parsed, _errors = candidates(log, "http://site.test")
    by_key = {(row["evidence"][0]["kind"], row["evidence"][0]["id"]): row
              for row in rows}
    item = by_key.get(("item", "999999")) or {}
    check("two visitors on one absent id are one candidate with a count of two",
          len(rows) == 2 and item.get("count") == 2, str(rows))
    check("the candidate carries no key, no predicate and no stamp",
          set(item) == {"producer", "verdict", "evidence", "count",
                        "proposed_closure"}, str(sorted(item)))
    check("the evidence URL is the absent page itself",
          (item.get("evidence") or [{}])[0].get("url") == "http://site.test/item/999999",
          str(item.get("evidence")))
    again, _parsed, _errors = candidates(list(reversed(log)), "http://site.test")
    check("the queue is byte-identical whatever order the log arrived in",
          json.dumps(rows, sort_keys=True) == json.dumps(again, sort_keys=True))

    def refuses(name, needle, bad_log):
        try:
            candidates(bad_log, "http://site.test")
        except Refusal as exc:
            ok = needle in str(exc)
            print(("PASS " if ok else "FAIL ") + name)
            if not ok:
                print(f"       saw: {exc}")
            return ok
        print("FAIL " + name + " (no refusal)")
        return False

    for name, needle, bad_log in (
        ("a sentence in the id position is refused, not keyed",
         "raw text never becomes a key",
         ["notthott-miss: item the-item-page-is-blank recorded_source_gap"]),
        ("an invented verdict is refused",
         "bad_verdict",
         ["notthott-miss: item 999 because"]),
        ("one id with two verdicts stops the run",
         "verdict_split",
         ["notthott-miss: item 999 recorded_source_gap",
          "notthott-miss: item 999 dead"]),
        ("a 404 with no miss line is blindness, not silence",
         "emitter_blind",
         ['notthott: 127.0.0.1 "GET /npc/999 HTTP/1.1" 404 -']),
    ):
        failures += 0 if refuses(name, needle, bad_log) else 1

    check("an empty log is zero candidates, not a failure",
          candidates([], "http://site.test")[0] == [])
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--log", default="-",
                        help="the site's log file, or - for stdin (default -)")
    parser.add_argument("--base-url", default=DEFAULT_URL,
                        help=f"the origin the site is served at (default {DEFAULT_URL}); "
                             "the promoter re-fetches it, so it must be reachable "
                             "from the host that runs the promoter")
    parser.add_argument("--out", default=str(QUEUE),
                        help=f"where the queue is written (default {QUEUE}); "
                             "- prints it instead")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    try:
        lines = read_log(args.log)
    except (FileNotFoundError, OSError) as exc:
        print(f"SKIP — log_absent: {exc}")
        return 3
    try:
        rows, parsed, errors = candidates(lines, args.base_url)
    except Refusal as exc:
        print(f"FAIL — {exc}")
        return 1
    payload = json.dumps(document(rows, args.base_url), indent=2) + "\n"
    if args.out == "-":
        sys.stdout.write(payload)
    else:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
        print(f"queue: {len(rows)} candidate(s) from {parsed} miss line(s)"
              f"{f', {errors} error line(s)' if errors else ''} -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
