#!/usr/bin/env python3
"""docs_gate.py — keeps the site-first, any-player intent in the written rules.

Static, no network. CI runs `--self-test` first, then the live scan.

What it refuses:

  * `wow-auction/router/settings/defaults.json` losing its `_comment`, or a
    comment that stops saying what the file is: a default for one operator, not
    the product's identity.
  * `AGENTS.md` (root and `wow-auction/`) losing the word "visitor", which is
    how each one states that character and market are per-request inputs. Delete
    the statement and the gate goes red; that is the point.
  * `AH-CONTRACT.md` losing the visitor/server split: one section must name who
    supplies character, realm, faction, race and professions (the visitor) and
    house, ruleset and cut (the server), and the contract must carry the
    "one market, one book" caveat.
  * any line in those docs that names the operator's character without saying
    why. The slug may appear as an operator default, a worked example or a
    fixture; a line that reads "Douglas's market" makes it the product's
    identity, which is the framing this gate exists to stop. Fenced code blocks
    are skipped: a sample JSON body is an illustration, not a claim.
  * a rule file naming a repo-relative `.py` or `.json` that is not in the
    checkout. `.hermes.md` once required `testing/question_gate.py` while the
    file lived only on an unmerged branch, so every session that followed the
    gates bullet got `No such file or directory`. A rule that names a file
    nobody can open is checked here now, not discovered by the next agent.

  * `ATTRIBUTION.md` losing either of its two lists, gaining a row without a
    link or with an empty cell, or leaving a `vendor/MANIFEST.json` entry
    unnamed. A design we took and did not credit is a debt; this makes the debt
    visible in a build instead of in an argument.

Why this is a separate file and not an extra check in `portability.py`: that
gate scans Python source for home paths, line endings and cross-module imports.
These are prose assertions over a different file set with their own allowlist,
and folding them into the portability report would make one failure message mean
two unrelated things.

Exit 0 clean, 1 violations found. `--self-test` builds a throwaway doc tree with
one planted violation per check and requires each to be caught, beside a clean
tree that must pass.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DOCS = ("AGENTS.md", "wow-auction/AGENTS.md", "wow-auction/AH-CONTRACT.md")
# Rule files whose named artifacts are checked. Every doc here is read; only
# DOCS above is required to exist.
RULE_DOCS = DOCS + (".hermes.md", "wow-chat/AGENTS.md", "RUNNING.md")
CONTRACT = "wow-auction/AH-CONTRACT.md"
SETTINGS = "wow-auction/router/settings/defaults.json"
ATTRIBUTION = "ATTRIBUTION.md"
# The terms cell names its file in backticks (`.../LICENSE`, `.../NOTICE.md`).
# A URL there is not readable from the checkout, so the token is resolved and a
# name nobody can open is refused.
TERMS_FILE = re.compile(
    r"`([A-Za-z0-9_][A-Za-z0-9_./-]*(?:LICEN[CS]E|NOTICE|COPYING|TERMS)[A-Za-z0-9_.-]*)`", re.I)
# The visible task marker: allowed while there is no file, refused once one is there.
NO_LICENCE = "no licence file in this tree"
TERMS_NAME = re.compile(r"^(?:LICEN[CS]E|NOTICE|COPYING|TERMS)", re.I)
CREDIT_PATH = re.compile(r"`([A-Za-z0-9_][A-Za-z0-9_./-]*)`")
# A terms file must be in version control, not only in a vendored checkout: a
# fresh clone has to be able to open it. Paths resolve from the workspace root.
PLACES = ("",)
VENDOR = "vendor/MANIFEST.json"
USES_HEADING = "what this project uses"
LEARNED_HEADING = "what this project learned from"
# The page section a credit row appears in at /thanks, or `ledger` for a row
# recorded here and deliberately not shown there.
ATTRIBUTION_GROUPS = ("data", "tools", "design", "ledger")
ARTIFACT = re.compile(r"`([A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:py|json))`")

# A mention is allowed only beside one of these words, on the same line.
PERSONAS = ("douglas",)
CONTEXT_MARKERS = ("operator", "example", "sample", "worked", "fixture",
                   "canary", "golden", "default", "deprecated")

VISITOR_FIELDS = ("character", "realm", "faction", "race", "professions")
SERVER_FIELDS = ("house", "ruleset", "cut")
CAVEAT = "one market, one book"

COMMENT_MIN_CHARS = 40
COMMENT_WORDS = ("operator", "identity")


def sections(text):
    """Split markdown into (heading, body) pairs, ignoring fenced code."""
    out = []
    heading, body, fence = "", [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and line.startswith("#"):
            out.append((heading, "\n".join(body)))
            heading, body = line.lower(), []
        else:
            body.append(line)
    out.append((heading, "\n".join(body)))
    return [(h, b) for h, b in out if h or b.strip()]


def read(root, rel):
    path = root / rel
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def check_persona_lines(violations, root, rel, text):
    fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        lowered = line.lower()
        hit = next((name for name in PERSONAS if name in lowered), None)
        if hit and not any(marker in lowered for marker in CONTEXT_MARKERS):
            violations.append(
                f"{rel}:{lineno}: persona-no-context: names {hit!r} as the player "
                f"with no operator/example/default marker on the line")


def check_docs(violations, root):
    texts = {}
    for rel in DOCS:
        text = read(root, rel)
        if text is None:
            violations.append(f"{rel}: missing-doc: the doc this gate asserts on is gone")
            continue
        texts[rel] = text
        check_persona_lines(violations, root, rel, text)

    for rel in ("AGENTS.md", "wow-auction/AGENTS.md"):
        text = texts.get(rel)
        if text is not None and "visitor" not in text.lower():
            violations.append(
                f"{rel}: intent-missing: no longer says what a visitor supplies")
    return texts


def check_settings(violations, root):
    text = read(root, SETTINGS)
    if text is None:
        violations.append(f"{SETTINGS}: missing-doc: the committed defaults are gone")
        return
    try:
        data = json.loads(text)
    except ValueError as exc:
        violations.append(f"{SETTINGS}: settings-json: not JSON ({exc})")
        return
    comment = data.get("_comment")
    if not isinstance(comment, str) or len(comment.strip()) < COMMENT_MIN_CHARS:
        violations.append(
            f"{SETTINGS}: settings-comment: `_comment` missing or too thin to state "
            f"that this is one operator's default")
        return
    lowered = comment.lower()
    missing = [word for word in COMMENT_WORDS if word not in lowered]
    if missing:
        violations.append(
            f"{SETTINGS}: settings-comment: `_comment` no longer says "
            f"{', '.join(missing)}; it is back to reading as the product's identity")


def check_contract(violations, root, texts):
    text = texts.get(CONTRACT)
    if text is None:
        return  # already reported as missing-doc

    lowered = text.lower()
    required = VISITOR_FIELDS + SERVER_FIELDS
    candidates = []
    for heading, body in sections(text):
        body_lower = body.lower()
        if "visitor" in body_lower and "server" in body_lower:
            candidates.append(body_lower)

    if not candidates:
        violations.append(
            f"{CONTRACT}: contract-split: no section says which fields the visitor "
            f"supplies and which the server owns")
    else:
        # The split is the section that names the most fields; the intro prose
        # mentions a visitor and a server without being the table of duties.
        split = max(candidates, key=lambda body: sum(f in body for f in required))
        missing = [f for f in required if f not in split]
        if missing:
            violations.append(
                f"{CONTRACT}: contract-field: the visitor/server section no longer "
                f"names {', '.join(missing)}")

    if CAVEAT not in lowered:
        violations.append(
            f"{CONTRACT}: contract-caveat: {CAVEAT!r} is gone; a plan must never "
            f"read as a cross-market or cross-character figure")


def table_rows(text, heading):
    """Data rows of the first markdown table under a heading, as cell lists."""
    rows, inside = [], False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            inside = heading in stripped.lower()
            continue
        if not inside or not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(cell and set(cell) <= set("-: ") for cell in cells):
            continue  # the |---|---| rule under the header
        rows.append(cells)
    return rows


def check_attribution(violations, root):
    """The credit ledger: both sections, every row linked, nothing vendored in secret.

    What this can check is shape: a section per list, four non-empty cells per row,
    a link in the second cell, and every `vendor/MANIFEST.json` entry named here.
    Whether a term is true is a person's job — a row that says "no licence file in
    this tree" is a task this gate is meant to keep visible, not a pass.
    """
    text = read(root, ATTRIBUTION)
    if text is None:
        violations.append(
            f"{ATTRIBUTION}: attribution-missing: the credit ledger is gone")
        return

    lowered = text.lower()
    for heading in (USES_HEADING, LEARNED_HEADING):
        if heading not in lowered:
            violations.append(
                f"{ATTRIBUTION}: attribution-section: no section headed {heading!r}")
            continue
        rows = table_rows(text, heading)[1:]
        if not rows:
            violations.append(
                f"{ATTRIBUTION}: attribution-section: {heading!r} has no table")
            continue
        for row in rows:
            thing = row[0] if row else "?"
            if len(row) != 5 or not all(row):
                violations.append(
                    f"{ATTRIBUTION}: attribution-row: {thing!r} is {len(row)} "
                    f"cell(s) with an empty one; a row is five — thing, "
                    f"link, terms, where, page section")
            elif not re.search(r"https?://", row[1]):
                violations.append(
                    f"{ATTRIBUTION}: attribution-row: {thing!r} has no link in "
                    f"its second cell")
            elif row[4].strip("`") not in ATTRIBUTION_GROUPS:
                violations.append(
                    f"{ATTRIBUTION}: attribution-group: {thing!r} names page "
                    f"section {row[4]!r}; use one of "
                    f"{", ".join(ATTRIBUTION_GROUPS)}")

    manifest = read(root, VENDOR)
    if manifest is not None:
        try:
            entries = json.loads(manifest).get("entries") or []
        except ValueError:
            entries = []
        for entry in entries:
            name = str(entry.get("name", "")).strip()
            if name and name.lower() not in lowered:
                violations.append(
                    f"{ATTRIBUTION}: attribution-vendor: {name!r} is in "
                    f"{VENDOR} with no row here")


def check_named_files(violations, root, texts):
    """A rule that names a file nobody can open is a rule nobody follows.

    Only repo-relative paths are checked. A bare script name points at a tool in
    the operator's own tree (`~/src/wow-tools/...`), and an absolute path is
    outside this checkout; both are named in the docs and neither is this
    tree's promise. A token resolves from the repository root first and from
    the naming doc's directory second, because a module's own AGENTS.md names
    its files beside itself (`render/html.py`).
    """
    checked = dict(texts)
    for rel in RULE_DOCS:
        if rel not in checked:
            text = read(root, rel)
            if text is not None:
                checked[rel] = text
    for rel, text in checked.items():
        for lineno, line in enumerate(text.splitlines(), 1):
            for token in ARTIFACT.findall(line):
                if "/" not in token or token.startswith(("~", "/")):
                    continue
                places = (root / token, root / Path(rel).parent / token)
                if not any(place.exists() for place in places):
                    violations.append(
                        f"{rel}:{lineno}: path-missing: names {token!r}, which "
                        f"is not in this checkout")


def check_attribution_terms(violations, root):
    """The terms a row claims must be readable from this checkout.

    Two failures, both a row that looks closed and is not:

      * the terms cell names a licence, notice or terms file that is not here,
        so the name is a URL with extra steps;
      * the terms cell still says "no licence file in this tree" while a terms
        file it names, or one beside the credit path, is here, so the excuse
        outlived the fact.

    What this cannot check is whether the file grants what the row says. That is
    a person reading the licence, which is why the file has to be here at all.
    """
    text = read(root, ATTRIBUTION)
    if text is None:
        return
    for row in table_rows(text, USES_HEADING)[1:]:
        if len(row) < 4 or not row[2]:
            continue
        thing, terms, where = row[0], row[2], row[3]
        present = []
        for token in TERMS_FILE.findall(terms):
            if not any((root / base / token).is_file() for base in PLACES):
                violations.append(
                    f"{ATTRIBUTION}: attribution-terms: {thing!r} names {token!r}, "
                    f"which is not in this checkout; a terms cell must point at a "
                    f"file a person can open")
            else:
                present.append(token)
        if NO_LICENCE not in terms.lower():
            continue
        for token in CREDIT_PATH.findall(where):
            place = root / token
            if not place.is_dir():
                continue
            found = sorted(p.name for p in place.iterdir()
                           if p.is_file() and TERMS_NAME.match(p.name))
            if found:
                present.append(f"{token}/{found[0]}")
                break
        if present:
            violations.append(
                f"{ATTRIBUTION}: attribution-stale: {thing!r} still says "
                f"{NO_LICENCE!r} but {present[0]} is here; record the terms in "
                f"the row")


def run_checks(root):
    violations = []
    texts = check_docs(violations, root)
    check_settings(violations, root)
    check_contract(violations, root, texts)
    check_attribution(violations, root)
    check_attribution_terms(violations, root)
    check_named_files(violations, root, texts)
    return violations


def report(violations):
    if violations:
        print(f"FAIL - {len(violations)} docs violation(s)")
        for line in violations:
            print(f"  {line}")
        return 1
    print("PASS - site-first intent intact: visitor/server split, one market one "
          "book, operator defaults labelled")
    return 0


# --- self-test -----------------------------------------------------------------

CLEAN = {
    "AGENTS.md": (
        "# Workspace\n\n"
        "The product is the site. A visitor supplies their own character.\n\n"
        "The committed defaults name `douglas-falcon` as one operator's character.\n"
        "```json\n"
        '{"player": {"character": "douglas-falcon"}}\n'
        "```\n"),
    "wow-auction/AGENTS.md": (
        "# Auction\n\n"
        "A visitor supplies character, realm, faction or race, and professions.\n"),
    CONTRACT: (
        "# AH contract\n\n"
        "## Who supplies what\n\n"
        "| supplied by | fields |\n|---|---|\n"
        "| visitor | `character`, `realm`, `faction` or `race`, `professions` |\n"
        "| server | `house`, `ruleset`, `cut` |\n\n"
        "**One market, one book.** A plan covers one house and one character.\n\n"
        "## Later\n\n"
        "The slug `douglas-falcon` is the operator default.\n"),
    SETTINGS: json.dumps({
        "schema": "wow-auction-settings/1",
        "_comment": ("Operator defaults, not the product's identity: the visitor "
                     "supplies the player, the server owns the market."),
        "market": {"house": 111, "ruleset": 2, "cut": 0.05},
        "player": {"character": "douglas-falcon", "professions": ["Alchemy"]},
    }, indent=2) + "\n",
    ".hermes.md": (
        "# Hermes operating rules — fixture\n\n"
        "- **Gates.** Quote `testing/docs_gate.py` after touching a rule.\n"),
    "RUNNING.md": (
        "# Running the site — fixture\n\n"
        "The local runner is `testing/docs_gate.py`.\n"),
    ATTRIBUTION: (
        "# Attribution\n\n"
        "## What this project uses\n\n"
        "| Thing | Link | Terms | Where the credit appears | Thanks page |\n"
        "|---|---|---|---|---|\n"
        "| pfQuest | https://github.com/shagu/pfQuest | MIT | the LICENSE beside it | data |\n\n"
        "## What this project learned from\n\n"
        "| Reference | Link | What we take | How it is credited | Thanks page |\n"
        "|---|---|---|---|---|\n"
        "| StarCraft II balance timeline | https://p.migdal.pl/sc2-balance-timeline/ "
        "| per-entity history | the page footer | design |\n"),
    VENDOR: json.dumps(
        {"entries": [{"name": "pfQuest", "version": "1.0", "licence": "MIT",
                      "upstream": "https://github.com/shagu/pfQuest"}]},
        indent=2) + "\n",
    "testing/docs_gate.py": "# stand-in for the real gate in the self-test tree\n",
}


def _clean_tree(base):
    for rel, text in CLEAN.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _codes(violations):
    out = []
    for line in violations:
        match = re.search(r": ([a-z-]+): ", line)
        out.append((line.split(":", 1)[0], match.group(1) if match else "?"))
    return out


def self_test():
    failures = 0
    cases = [
        # (name, file, mutation, expected code)
        ("persona as the player", "AGENTS.md",
         lambda t: t + "\nDouglas's market is the only market this tool serves.\n",
         "persona-no-context"),
        ("persona in a deep module doc", "wow-auction/AGENTS.md",
         lambda t: t + "\nThe player is Douglas Falcon.\n",
         "persona-no-context"),
        ("settings comment removed", SETTINGS,
         lambda t: json.dumps({k: v for k, v in json.loads(t).items()
                               if k != "_comment"}, indent=2) + "\n",
         "settings-comment"),
        ("settings comment stops naming the operator", SETTINGS,
         lambda t: json.dumps(dict(json.loads(t), _comment=(
             "Market settings for the site. Every value is validated on load and "
             "refused when it is outside the documented range.")), indent=2) + "\n",
         "settings-comment"),
        ("contract split removed", CONTRACT,
         lambda t: t.replace("Who supplies what", "Notes").replace(
             "visitor", "caller").replace("server", "host"),
         "contract-split"),
        ("visitor profession field dropped", CONTRACT,
         lambda t: t.replace(", `professions`", ""),
         "contract-field"),
        ("one market, one book caveat dropped", CONTRACT,
         lambda t: t.replace("**One market, one book.**", "**Scope.**"),
         "contract-caveat"),
        ("root doc stops naming the visitor", "AGENTS.md",
         lambda t: t.replace("A visitor supplies their own character.",
                             "The character is configured at deploy time."),
         "intent-missing"),
        ("a gate named in the rules is not in the tree", ".hermes.md",
         lambda t: t.replace("`testing/docs_gate.py`",
                             "`testing/question_gate.py`"),
         "path-missing"),
        ("a local-run doc names a runner that is not in the tree", "RUNNING.md",
         lambda t: t.replace("testing/docs_gate.py",
                             "testing/missing_runner.py"),
         "path-missing"),
        ("credit ledger loses its inspiration section", ATTRIBUTION,
         lambda t: t.replace("## What this project learned from", "## Notes"),
         "attribution-section"),
        ("a credit row loses its link", ATTRIBUTION,
         lambda t: t.replace("https://p.migdal.pl/sc2-balance-timeline/",
                             "the site"),
         "attribution-row"),
        ("a vendored file has no ledger row", ATTRIBUTION,
         lambda t: t.replace(
             "| pfQuest | https://github.com/shagu/pfQuest | MIT | the LICENSE beside it |",
             "| quest data | https://example.com/questdata | MIT | the LICENSE beside it |"),
         "attribution-vendor"),
    ]

    with tempfile.TemporaryDirectory(prefix="docs-gate-selftest-") as tmp:
        base = Path(tmp)
        clean = base / "clean"
        clean.mkdir()
        _clean_tree(clean)
        clean_violations = run_checks(clean)
        if clean_violations:
            print(f"SELFTEST FAIL - clean tree not green: {clean_violations}")
            failures += 1

        for index, (name, rel, mutate, expected) in enumerate(cases):
            case = base / f"case-{index}"
            case.mkdir()
            _clean_tree(case)
            target = case / rel
            target.write_text(mutate(target.read_text(encoding="utf-8")),
                              encoding="utf-8")
            found = _codes(run_checks(case))
            hits = [code for path, code in found if path == rel]
            if expected not in hits:
                print(f"SELFTEST FAIL - {name}: expected {expected!r} on {rel}, "
                      f"got {found}")
                failures += 1
            elif len(found) != 1:
                print(f"SELFTEST FAIL - {name}: expected exactly one violation, "
                      f"got {found}")
                failures += 1


        # The terms canaries build their own tree: they test a row and the file
        # that appears beside it, not a mutation of the clean ledger.
        for name, terms, files, expected in (
            ("a licence that arrived leaves the old excuse behind",
             "No licence file in this tree.", {"LICENSE": "MIT\n"}, "attribution-stale"),
            ("a row names a licence file nobody can open",
             "MIT, `data/sources/a/LICENSE`", {}, "attribution-terms"),
        ):
            case = base / ("terms-" + expected)
            case.mkdir()
            (case / "data/sources/a").mkdir(parents=True)
            for leaf, body in files.items():
                (case / "data/sources/a" / leaf).write_text(body, encoding="utf-8")
            ledger = (
                "# Attribution\n\n## What this project uses\n\n"
                "| Thing | Link | Terms | Where the credit appears | Thanks page |\n"
                "|---|---|---|---|---|\n"
                "| a source | https://example.com | " + terms + " | `data/sources/a` | data |\n\n"
                "## What this project learned from\n\n"
                "| Reference | Link | What we take | How it is credited | Thanks page |\n"
                "|---|---|---|---|---|\n"
                "| a design | https://example.com/d | an idea | the footer | design |\n")
            (case / ATTRIBUTION).write_text(ledger, encoding="utf-8")
            found = _codes(run_checks(case))
            hits = [code for path, code in found if path == ATTRIBUTION]
            if expected not in hits:
                print(f"SELFTEST FAIL - {name}: expected {expected!r} on "
                      f"{ATTRIBUTION}, got {found}")
                failures += 1

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print(f"PASS - clean tree green, every planted violation caught ({len(cases)})")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    root = ROOT
    if "--root" in argv:
        root = Path(argv[argv.index("--root") + 1]).resolve()
    return report(run_checks(root))


if __name__ == "__main__":
    sys.exit(main())
