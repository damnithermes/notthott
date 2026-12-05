#!/usr/bin/env python3
"""torture_probe.py — ask the deployed site the questions players actually ask.

The walking skeleton of the dogfood loop: it takes the question corpus (real
questions, each with the forum post it came from), asks the deployed beta's
`/ask?q=` door, and records what came back in four outcomes rather than one:

    answered   the answer region rendered
    refused    a notice, with the sentence the site used
    searched   it fell through to the search page (no answer, no refusal)
    crashed    a 5xx, a timeout, or a body that is not the site

`answered` is not the same as `correct`, and this script does not pretend
otherwise: `truth` scoring needs an oracle per question, which is the card that
follows. What it can say today is which questions get no answer at all — and
that is already a fix list, because the site holds the data for most of them.

    python3 testing/torture_probe.py --base http://10.0.1.104:8080
    python3 testing/torture_probe.py --base … --out docs/qa/torture/ledger.json
    python3 testing/torture_probe.py --self-test          # classification only

Exit 0 when the run completed, 1 when the site was unreachable, 2 on usage.
The ledger is written even when probes fail: a run that cannot reach the site
records the skip and leaves the cadence alone.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
LEDGER = ROOT / "docs" / "qa" / "torture" / "ledger.json"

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


def outcome_of(status: int, body: str) -> tuple[str, str]:
    """(outcome, the site's own words) for one response.

    Order matters. The ask door wraps *every* answer in a `role="status"`
    region, refusals and menus included, so the region alone proves nothing:
    a notice is a refusal, the search page is a fall-through, and only what is
    left is an answer. An answer page can still contain a prose refusal (the
    leveling route says so when no quest log was supplied); deciding that needs
    an oracle, which is the next card, so this one records the route and lets a
    human read it rather than guessing.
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
    status, body = ask(base, question, timeout)
    if status == 0:
        outcome, detail = "crashed", body[:160]
    else:
        outcome, detail = outcome_of(status, body)
    entity = named_entity(body) if outcome == "answered" else None
    expected = EXPECTED_KIND.get(row.get("intent") or "")
    # `answered` plus a named entity of the wrong kind is the one correctness
    # signal this skeleton can make without an oracle per question.
    verdict = "unscored"
    if outcome == "answered" and expected and entity:
        verdict = "right-kind" if entity[0] == expected else "wrong-kind"
    return {
        "id": row.get("id"),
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


def run(base: str, corpus: Path, out: Path, timeout: int, limit: int) -> int:
    rows = json.loads(corpus.read_text(encoding="utf-8"))
    rows = rows if isinstance(rows, list) else rows.get("questions") or []
    if limit:
        rows = rows[:limit]
    if not rows:
        print(f"no probes in {corpus}", file=sys.stderr)
        return 2

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = [probe(base, row, timeout) for row in rows]
    counts: dict[str, int] = {}
    verdicts: dict[str, int] = {}
    for item in results:
        counts[item["outcome"]] = counts.get(item["outcome"], 0) + 1
        verdicts[item["verdict"]] = verdicts.get(item["verdict"], 0) + 1

    total = len(results)
    reachable = counts.get("crashed", 0) < total
    answered = counts.get("answered", 0)
    pass_rate = round(answered / total, 3) if total else 0.0

    document = {
        "run_at": started,
        "base": base,
        "corpus": str(corpus.relative_to(ROOT)),
        "probes": total,
        "outcomes": counts,
        "verdicts": verdicts,
        "pass_rate": pass_rate,
        "cadence": "burst",
        "reachable": reachable,
        "results": results,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    history = []
    if out.is_file():
        try:
            previous = json.loads(out.read_text(encoding="utf-8"))
            history = (previous.get("yields") or [])[-50:]
        except (ValueError, OSError):
            history = []
    history.append({"run_at": started, "probes": total, "answered": answered,
                    "pass_rate": pass_rate,
                    "new_classes": counts.get("searched", 0) + counts.get("crashed", 0)})
    document["yields"] = history
    out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")

    print(f"{total} probes against {base} at {started}")
    for name in ("answered", "refused", "searched", "crashed"):
        if counts.get(name):
            print(f"  {name:<9} {counts[name]:>3}")
    if verdicts.get("wrong-kind"):
        print(f"  wrong-kind {verdicts['wrong-kind']:>2}")
    print(f"  answered rate {pass_rate:.0%}  ·  ledger {out}")
    if not reachable:
        print("SKIPPED: the site did not answer; cadence left alone", file=sys.stderr)
        return 1

    failures = [r for r in results if r["outcome"] in ("searched", "crashed")]
    if failures:
        print("\nno answer at all (the fix list):")
        for item in failures[:10]:
            print(f"  {item['id']} [{item['family']}] {item['question'][:64]}")
            print(f"      {item['outcome']}: {item['detail'][:90]}")
    return 0


def self_test() -> int:
    """The classifier, on bodies the site really returns."""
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
    failures = 0
    for expected, status, body in cases:
        got, detail = outcome_of(status, body)
        if got != expected:
            print(f"SELFTEST FAIL: expected {expected}, got {got} ({body[:40]!r})")
            failures += 1
    entity = named_entity('<div role="status">x <a href="/quest/7787">q</a></div>')
    if entity != ("quest", "7787"):
        print(f"SELFTEST FAIL: entity read as {entity!r}")
        failures += 1
    if failures:
        print(f"FAIL self-test: {failures} check(s)")
        return 1
    print(f"PASS self-test: {len(cases) + 1} classification check(s)")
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
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    return run(args.base, args.corpus, args.out, args.timeout, args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
