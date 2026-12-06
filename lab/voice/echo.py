#!/usr/bin/env python3
"""echo.py — a template may not reuse the corpus's words.

The register rewrite is the point; copying is not. A five-word run shared with
any harvested comment is refused by name (`corpus-echo`), because five words is
long enough that the match is a quotation and short enough that a rewrite which
paraphrases structure still passes. A template that says the same kind of thing
in its own words passes: the gate checks sequences, not similarity.

The gate's path is not just this check. `--check` runs the corpus through
`harvest.verify()` first — so a capture with no provenance row or a wrong hash
stops the gate before a single template is compared — and then runs
`testing/claims.py`, whose lineage rule is what keeps a sentence like "in the
style of a 2006 comment" from shipping without an artefact. Neither existing
refusal is reimplemented here.

    python3 lab/voice/echo.py                 # verify, echo, claims
    python3 lab/voice/echo.py --no-claims     # verify and echo only
    python3 lab/voice/echo.py --self-test
    python3 lab/voice/echo.py --json

Exit 0 = no template quotes the corpus; 1 = a template echoes it (named); 2 = a
refusal or a named gap.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lab" / "voice"))
import harvest  # noqa: E402  (the corpus and its provenance owner)

TEMPLATES = ("wow-site/data/comments/item.json",
             "wow-site/data/comments/quest.json")
SHINGLE = 5
WORD = re.compile(r"[A-Za-z0-9']+")
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")
CLAIMS = "testing/claims.py"


class Echo(Exception):
    """A template that repeats the corpus, named with the evidence."""


def words(text: str) -> list[str]:
    return [w.casefold() for w in WORD.findall(PLACEHOLDER.sub(" ", text))]


def shingles(sequence: list[str], size: int = SHINGLE) -> set[tuple[str, ...]]:
    return {tuple(sequence[i:i + size]) for i in range(len(sequence) - size + 1)}


def digest(sequence: tuple[str, ...]) -> str:
    """The matched run, fingerprinted rather than quoted: the file is not ours."""
    return hashlib.sha256(" ".join(sequence).encode("utf-8")).hexdigest()[:12]


def index_corpus(comments: list[dict]) -> dict[tuple[str, ...], str]:
    """Every five-word run in the corpus, and the page it came from."""
    index: dict[tuple[str, ...], str] = {}
    for comment in comments:
        for run in shingles(words(comment["body"])):
            index.setdefault(run, comment.get("page", "corpus"))
    return index


def echoes(templates: list[dict], corpus: dict[tuple[str, ...], str]) -> list[dict]:
    """Every template that shares a five-word run, in file then template order."""
    found = []
    for entry in templates:
        for run in sorted(shingles(words(entry["text"]))):
            if run in corpus:
                found.append({"id": entry["id"], "page": corpus[run],
                              "fingerprint": digest(run)})
                break
    return found


def load_templates(path: str) -> list[dict]:
    document = json.loads((ROOT / path).read_text(encoding="utf-8"))
    return document["templates"]


def check(check_claims: bool = True) -> dict:
    """The whole gate: provenance, then echo, then the tree's claim audit."""
    verified = harvest.verify()
    corpus: dict[tuple[str, ...], str] = {}
    for target in harvest.load_targets():
        been = f"{target['kind']}-{target['id']}"
        for comment in harvest.comments_of(target):
            for run in shingles(words(comment["body"])):
                corpus.setdefault(run, been)
    report = {"pages": verified["pages"], "comments": verified["comments"],
              "runs": len(corpus), "templates": 0, "echoes": []}
    for path in TEMPLATES:
        templates = load_templates(path)
        report["templates"] += len(templates)
        for echo in echoes(templates, corpus):
            echo["file"] = path
            report["echoes"].append(echo)
    if report["echoes"]:
        first = report["echoes"][0]
        raise Echo(f"corpus-echo: {first['file']} template {first['id']!r} shares a "
                   f"{SHINGLE}-word run with {first['page']} "
                   f"(sha256 {first['fingerprint']})")
    if check_claims:
        done = subprocess.run([sys.executable, CLAIMS], cwd=ROOT)
        if done.returncode != 0:
            raise Echo(f"claims-refused: {CLAIMS} exit {done.returncode}; the echo "
                       "gate does not pass a tree whose claims do not")
    return report


# ------------------------------------------------------------------ self-test

CANARY_CORPUS = (
    "I farmed the whole camp for eleven evenings and the last one finally "
    "paid, then the guild asked me to run it again for the tank"
)
CANARY_SHAPE = (
    "I farmed the whole camp for eleven evenings and the last one finally "
    "paid, then the guild asked me to run it again for the tank"
)
CANARY_ORIGINAL = (
    "I ran that camp eleven nights straight before it dropped, and then the "
    "raid wanted a second copy for the off tank"
)


def self_test() -> int:
    checks = []
    corpus = index_corpus([{"body": CANARY_CORPUS, "page": "item-1"}])
    checks.append(("a copied five-word run is found",
                   bool(echoes([{"id": "copy", "text": CANARY_SHAPE}], corpus))))
    checks.append(("the same shape in original words passes",
                   not echoes([{"id": "fresh", "text": CANARY_ORIGINAL}], corpus)))
    checks.append(("a four-word coincidence is not an echo",
                   not echoes([{"id": "short", "text": "the whole camp for"}],
                              corpus)))
    checks.append(("a placeholder's name is not a word",
                   "drop_npc" not in words("{drop_npc} in {drop_zone}")
                   and words("{drop_npc}") == []))
    checks.append(("a five-word run fingerprints, not quotes",
                   len(digest(tuple(words(CANARY_CORPUS)[:SHINGLE]))) == 12))
    checks.append(("an empty corpus accuses nobody", not echoes(
        [{"id": "fresh", "text": CANARY_ORIGINAL}], index_corpus([]))))
    with tempfile.TemporaryDirectory(prefix="voice-echo-") as tmp:
        fake = Path(tmp) / "templates.json"
        fake.write_text(json.dumps({"templates": [
            {"id": "copy", "text": CANARY_SHAPE}]}), encoding="utf-8")
        found = json.loads(fake.read_text(encoding="utf-8"))["templates"]
        checks.append(("a planted copy is refused by name",
                       bool(echoes(found, corpus))))
    passed = sum(1 for _, ok in checks if ok)
    for label, ok in checks:
        print(f"  {'ok  ' if ok else 'FAIL'} {label}")
    print(f"self-test: {passed}/{len(checks)} checks passed")
    return 0 if passed == len(checks) else 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--no-claims", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv[1:])
    if args.self_test:
        return self_test()
    try:
        report = check(check_claims=not args.no_claims)
    except harvest.dr.Refusal as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    except harvest.Gap as gap:
        print(f"gap: {gap}", file=sys.stderr)
        return 2
    except Echo as echo:
        print(f"refused: {echo}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{report['templates']} templates, {report['runs']} five-word runs "
              f"from {report['comments']} comments over {report['pages']} pages; "
              "no template shares one")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
