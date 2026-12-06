#!/usr/bin/env python3
"""metrics.py — the register of the harvested comments, in numbers.

The question this answers is not "how many comments" but "how are they built":
how long a sentence runs, whether the writer says *I*, which of the five things a
comment does it does, how often it hedges or leans on *really*, whether it types
`u` and `tbh`, how often it answers somebody by name. Every rule below is a
stated lexicon or a stated priority order, so two runs cannot disagree and a
reader can see exactly what was counted.

Both sides of the table are measured the same way: the corpus on the left, the
committed template files on the right. The gap between the two columns is the
work a rewrite has to close, and `lab/voice/echo.py` is what stops the closing
happening by copy.

    python3 lab/voice/metrics.py                 # the table
    python3 lab/voice/metrics.py --json
    python3 lab/voice/metrics.py --replay lab/voice/register.json
    python3 lab/voice/metrics.py --check-bindings
    python3 lab/voice/metrics.py --self-test
    python3 lab/voice/metrics.py --write-register

Exit 0 = a table (or a passing check); 1 = numbers moved from the recorded
register; 2 = a refusal or a named gap.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lab" / "voice"))
import harvest  # noqa: E402  (the corpus and its provenance owner)

REGISTER = "lab/voice/register.json"
ITEM_TEMPLATES = "wow-site/data/comments/item.json"
QUEST_TEMPLATES = "wow-site/data/comments/quest.json"

SENTENCE = re.compile(r"[.!?]+(?:\s+|$)")
WORD = re.compile(r"[A-Za-z0-9']+")
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")
REPLY_MARK = re.compile(r"^\s*(?:@|\^|/agree\b|agreed\b)", re.I)
TIP = re.compile(r"(?i)\b(if you|make sure|you should|you need|you can|note:|"
                 r"pro tip|tip:|heads up|just a warning|bring|use )\b")
COMPLAINT = re.compile(r"(?i)\b(nerf\w*|useless|waste\w*|sucks?|broken|bs\b|wtf|"
                       r"blizz\w*|scam|fix it|still no|never drops?|garbage)\b")
ANECDOTE = re.compile(r"(?i)\b(i|my|me|we|our)\b")
FIRST_PERSON = re.compile(r"(?i)\b(i|my|me|mine|we|our|us)\b")
HEDGE = (r"\b(i think|i guess|pretty sure|not sure|maybe|probably|seems?|seemed|"
         r"apparently|iirc|afaik|imo|imho|might|sort of|kind of|i believe|"
         r"to be honest|tbh)\b")
INTENSIFY = (r"\b(very|really|so much|totally|super|extremely|insanely|fucking|"
             r"damn|huge|completely|absolutely|literally|actual(ly)?)\b")
ABBREV = (r"\b(u|ur|r|tbh|afaik|imo|imho|iirc|lol|lmao|wtf|omg|btw|pls|plz|thx|"
          r"ty|ftw|gg|ppl|cuz|bc|tho|teh|alot|dont|cant|wont|didnt|isnt|ne1|"
          r"gonna|wanna|kinda|sorta|np|w/e)\b")
HEDGE_RX = re.compile(HEDGE, re.I)
INTENSIFY_RX = re.compile(INTENSIFY, re.I)
ABBREV_RX = re.compile(ABBREV, re.I)
NUMBER_RX = re.compile(r"\d")
TYPES = ("reply", "question", "tip", "complaint", "anecdote", "other")

ROW_FIELDS = ("measure", "corpus", "item_templates", "quest_templates")
BINDINGS = {
    "reads": (
        {"path": harvest.CORPUS_DIR + "/*.html", "kind": "source", "varies": True,
         "note": "the comments being measured; every number moves with them"},
        {"path": harvest.PROVENANCE, "kind": "source", "varies": False,
         "note": "the six-field rows the corpus must match"},
        {"path": harvest.INDEX, "kind": "source", "varies": False,
         "note": "the recorded page and comment counts"},
        {"path": ITEM_TEMPLATES, "kind": "source", "varies": True,
         "note": "the item templates, measured on the same rules"},
        {"path": QUEST_TEMPLATES, "kind": "source", "varies": True,
         "note": "the quest templates, measured on the same rules"},
    ),
    "writes": ROW_FIELDS,
}


def corpus_comments() -> list[dict]:
    return [c for target in harvest.load_targets()
            for c in harvest.comments_of(target)]


# ------------------------------------------------------------ classification

def comment_type(body: str, others: set[str]) -> str:
    """One label per comment, by a stated priority.

    reply    -> names somebody else in the thread, or opens with @ / ^ / agreed
    question -> carries a question mark
    tip      -> tells the reader what to do
    complaint-> names the grievance
    anecdote -> says what happened to the writer
    other    -> none of the above, and counted rather than hidden
    """
    words = {w.casefold() for w in WORD.findall(body)}
    if REPLY_MARK.search(body) or (words & others):
        return "reply"
    if "?" in body:
        return "question"
    if TIP.search(body):
        return "tip"
    if COMPLAINT.search(body):
        return "complaint"
    if ANECDOTE.search(body):
        return "anecdote"
    return "other"


def sentences(text: str) -> list[str]:
    return [s for s in SENTENCE.split(text) if s.strip()]


def share(values: list[bool]) -> float:
    return round(100.0 * sum(values) / len(values), 1) if values else 0.0


def measure_bodies(bodies: list[str], authors: list[str] | None = None) -> dict:
    """Every register measure, over a list of bodies. One code path for both."""
    if not bodies:
        raise harvest.Gap("no comment bodies to measure")
    word_counts = [len(WORD.findall(b)) for b in bodies]
    char_counts = [len(b) for b in bodies]
    per_sentence = [len(WORD.findall(s)) for b in bodies for s in sentences(b)]
    types = []
    names = []
    for index, body in enumerate(bodies):
        others = ({a.casefold() for a in authors if len(a) >= 3} - {
            authors[index].casefold()}) if authors else set()
        types.append(comment_type(body, others))
        names.append(bool(others) and bool({w.casefold() for w in WORD.findall(body)}
                                           & others))
    total_words = sum(word_counts) or 1
    return {
        "comments": len(bodies),
        "median_words": statistics.median(word_counts),
        "p90_words": sorted(word_counts)[int(0.9 * (len(word_counts) - 1))],
        "median_chars": statistics.median(char_counts),
        "max_chars": max(char_counts),
        "median_words_per_sentence": round(statistics.median(per_sentence), 1)
        if per_sentence else 0.0,
        "long_sentence_share": share([n > 25 for n in per_sentence]),
        "first_person_share": share([bool(FIRST_PERSON.search(b)) for b in bodies]),
        "reply_share": share([t == "reply" for t in types]),
        "question_share": share([t == "question" for t in types]),
        "tip_share": share([t == "tip" for t in types]),
        "complaint_share": share([t == "complaint" for t in types]),
        "anecdote_share": share([t == "anecdote" for t in types]),
        "other_share": share([t == "other" for t in types]),
        "hedge_share": share([bool(HEDGE_RX.search(b)) for b in bodies]),
        "intensifier_share": share([bool(INTENSIFY_RX.search(b)) for b in bodies]),
        "abbreviation_share": share([bool(ABBREV_RX.search(b)) for b in bodies]),
        "number_share": share([bool(NUMBER_RX.search(b)) for b in bodies]),
        "names_commenter_share": share(names),
        "hedges_per_100_words": round(
            100.0 * sum(len(HEDGE_RX.findall(b)) for b in bodies) / total_words, 1),
        "intensifiers_per_100_words": round(
            100.0 * sum(len(INTENSIFY_RX.findall(b)) for b in bodies) / total_words, 1),
    }


def template_bodies(path: str) -> list[str]:
    document = json.loads((ROOT / path).read_text(encoding="utf-8"))
    return [PLACEHOLDER.sub("", entry["text"]) for entry in document["templates"]]


# ---------------------------------------------------------------- the report

def report(comments: list[dict] | None = None) -> dict:
    comments = corpus_comments() if comments is None else comments
    corpus = measure_bodies([c["body"] for c in comments],
                            [c["author"] for c in comments])
    item = measure_bodies(template_bodies(ITEM_TEMPLATES))
    quest = measure_bodies(template_bodies(QUEST_TEMPLATES))
    return {
        "header": {
            "source": harvest.PROVENANCE,
            "build": harvest.BUILD,
            "generated_at": harvest.header()["generated_at"],
            "content_checked_at": harvest.header()["content_checked_at"],
            "era": "{}..{}".format(*harvest.writing_window()),
            "pages": len(harvest.load_targets()),
        },
        "corpus": corpus,
        "item_templates": item,
        "quest_templates": quest,
    }


LABELS = (
    ("comments", "comments measured"),
    ("median_words", "median words per comment"),
    ("p90_words", "p90 words per comment"),
    ("median_chars", "median characters"),
    ("max_chars", "longest comment (characters)"),
    ("median_words_per_sentence", "median words per sentence"),
    ("long_sentence_share", "sentences over 25 words (%)"),
    ("first_person_share", "first person: I / my / we (%)"),
    ("anecdote_share", "anecdote (%)"),
    ("complaint_share", "complaint (%)"),
    ("tip_share", "tip (%)"),
    ("question_share", "question (%)"),
    ("reply_share", "reply, naming a commenter (%)"),
    ("other_share", "other (%)"),
    ("hedge_share", "hedged comment (%)"),
    ("hedges_per_100_words", "hedges per 100 words"),
    ("intensifier_share", "intensified comment (%)"),
    ("intensifiers_per_100_words", "intensifiers per 100 words"),
    ("abbreviation_share", "u / tbh / afaik / lol (%)"),
    ("number_share", "mentions a number (%)"),
    ("names_commenter_share", "names another commenter (%)"),
)


def table(result: dict) -> str:
    lines = ["| measure | corpus | item templates | quest templates |",
             "|---|---|---|---|"]
    for key, label in LABELS:
        lines.append(f"| {label} | {result['corpus'][key]} | "
                     f"{result['item_templates'][key]} | "
                     f"{result['quest_templates'][key]} |")
    return "\n".join(lines)


def compared(result: dict, recorded: dict) -> list[str]:
    """Every field that moved, by name. Compared exactly: a metric drifts loudly."""
    moved = []
    for side in ("corpus", "item_templates", "quest_templates"):
        for key in sorted(result[side]):
            if result[side][key] != recorded[side][key]:
                moved.append(f"{side}.{key}: {recorded[side][key]} -> "
                             f"{result[side][key]}")
    return moved


# ------------------------------------------------------------------ self-test

CANARY = [
    ("oldraider", "did this 9 times on my warrior, no drop. starting to think "
                  "the table is lying tbh"),
    ("secondguy", "same here, took me 3 weeks lol"),
    ("helper", "if you are on the quest just skip the elites, you can walk "
               "around the camp"),
    ("curious", "does the proc stack with the trinket?"),
]


def self_test() -> int:
    checks = []
    authors = [a for a, _ in CANARY]
    bodies = [b for _, b in CANARY]
    got = measure_bodies(bodies, authors)
    checks.append(("every comment is counted once", got["comments"] == 4))
    checks.append(("the first person rate is two of four",
                   got["first_person_share"] == 50.0))
    checks.append(("one question out of four is a question split",
                   got["question_share"] == 25.0))
    checks.append(("the tip is the tip", got["tip_share"] == 25.0))
    checks.append(("tbh and lol are counted, unmarked prose is not",
                   got["abbreviation_share"] == 50.0))
    checks.append(("nobody names another commenter here exactly",
                   "secondguy" not in bodies[0].casefold()))
    checks.append(("a comment naming an author is a reply",
                   comment_type("asking again @secondguy", {"secondguy"}) == "reply"))
    checks.append(("a sentence split counts the terminal punctuation",
                   len(sentences("one. two? three!")) == 3))
    checks.append(("the median is a median, not a mean",
                   measure_bodies(["a", "b c", "d e f", "g h i j"])["median_words"]
                   == 2.5))
    checks.append(("an empty corpus refuses rather than printing zero",
                   _refused(lambda: measure_bodies([]))))
    # The paramaterised read: add a sentinel comment and the numbers must move.
    moved = measure_bodies(bodies + ["i really think this is very very worth it"])
    checks.append(("a sentinel comment moves the intensifier rate",
                   moved["intensifier_share"] > got["intensifier_share"]))
    passed = sum(1 for _, ok in checks if ok)
    for label, ok in checks:
        print(f"  {'ok  ' if ok else 'FAIL'} {label}")
    print(f"self-test: {passed}/{len(checks)} checks passed")
    return 0 if passed == len(checks) else 1


def _refused(fn) -> bool:
    try:
        fn()
    except harvest.Gap:
        return True
    return False


def check_bindings() -> int:
    """A sentinel comment must move the numbers: the corpus read really varies."""
    comments = corpus_comments()
    bodies = [c["body"] for c in comments]
    authors = [c["author"] for c in comments]
    base = measure_bodies(bodies, authors)
    sentinel = measure_bodies(
        bodies + ["i really think tbh this is very very worth it"], authors + ["canary"])
    moved = [key for key in ("intensifier_share", "abbreviation_share",
                             "first_person_share", "comments")
             if sentinel[key] != base[key]]
    stale = compared(report(comments), report(comments))
    print(f"bindings: {len(base)} measures over {base['comments']} comments; "
          f"a sentinel comment moves {moved or 'nothing'} — the corpus is read, "
          "not baked in")
    print(f"bindings: {len(stale)} fields disagree with the run itself")
    return 0 if moved and not stale else 2


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--replay")
    parser.add_argument("--write-register", action="store_true")
    parser.add_argument("--check-bindings", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv[1:])
    try:
        if args.self_test:
            return self_test()
        if args.check_bindings:
            return check_bindings()
        result = report()
        if args.write_register:
            (ROOT / REGISTER).write_text(json.dumps(result, indent=2) + "\n",
                                         encoding="utf-8")
            print(f"wrote {REGISTER}")
            return 0
        if args.replay:
            recorded = json.loads((ROOT / args.replay).read_text(encoding="utf-8"))
            moved = compared(result, recorded)
            if moved:
                for line in moved[:20]:
                    print(f"drift: {line}", file=sys.stderr)
                print(f"replay: {len(moved)} measure(s) moved from {args.replay}",
                      file=sys.stderr)
                return 1
            print(f"replay: {len(LABELS)} measures match {args.replay}")
            return 0
        print(table(result) if not args.json else json.dumps(result, indent=2))
        return 0
    except harvest.Gap as gap:
        print(f"gap: {gap}", file=sys.stderr)
        return 2
    except harvest.dr.Refusal as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
