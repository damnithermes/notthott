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

  * a changelog fragment that does not parse (`changelog.d/<card>-<slug>.md`
    naming a heading outside Keep a Changelog's set, or holding no bullet), or
    an assembled `CHANGELOG.md` with no `## [Unreleased]` section. The fragment
    vocabulary is `testing/changelog.py`'s, imported rather than restated: two
    copies of it would disagree on the first edit.

  * a 0-byte `.db` under `wow-sync/databases` that is not one of the paths
    `db_paths.py` resolves. Such a file is indistinguishable from a real,
    freshly-reset database: it answers every query with "no rows", so the next
    agent reads a wrong filename as a data gap. This happened (a quest answer
    spent an hourly Wowhead quota because `wow-sync/databases/wow_read.db` was
    an empty stub), so the shape is refused here, naming the file and the
    resolved path it should have been. A canonical file that is empty is left
    to `read_model_status.py`, which reports its rows and age.

  * a canonical rule sentence living outside its home file. WORKFLOW.md was the
    single authoritative workflow source; it was retired on 2026-12-11, so the
    registry below carries no topics and no rule is written down in one home
    any more. `testing/canonical-sentences.json` still registers a sentence and
    its home, matched after normalisation, so a restatement in a derived rule
    file fails here instead of drifting, and it names the pointer each derived
    file must carry for a topic it abbreviates: a one-line summary without its
    pointer is refused, because a bare summary drifts and a bare pointer says
    nothing. An empty `topics` list is legal and the self-test keeps the
    mechanism canaried.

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

import hashlib
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DOCS = ("AGENTS.md", "wow-auction/AGENTS.md", "wow-auction/AH-CONTRACT.md")
# Rule files whose named artifacts are checked. Every doc here is read; only
# DOCS above is required to exist.
RULE_DOCS = DOCS + (".hermes.md", "wow-site/AGENTS.md", "RUNNING.md",
                        "docs/data.md", "docs/qa/autonomy/ITERATIONS.md",
                        "docs/qa/autonomy/WATCHDOG.md",
                        # The torture loop's contract and its key grammar. Both
                        # name repo-relative scripts, so a renamed probe or a
                        # moved ledger turns path-missing here instead of rotting
                        # a rule nobody re-reads.
                        "docs/qa/torture/LEDGER.md",
                        "docs/qa/torture/IDENTITY.md",
                        # The PR triage rules name their own scripts and the
                        # fixture their canaries live in; a rename turns
                        # path-missing here instead of rotting a rule nobody
                        # re-reads.
                        "docs/qa/PR-TRIAGE.md",
                        # The comment era rule names the code and the two
                        # template files, so a move has to be caught here.
                        "docs/comment-timeline.md",
                        # The worker environment names the two scripts that
                        # enforce a card's `Needs:` line, so a rename turns
                        # path-missing here instead of rotting the contract.
                        "docs/qa/WORKER-ENV.md",
                        # The coverage map names the index builder, the gate that
                        # reads it and the corpus it maps; a rename has to be
                        # caught here, not by the next reader.
                        "docs/data-coverage.md",
                        # The triage runbook names its runner and the replay's
                        # fixture cases; a rename of either has to fail here
                        # before the runbook points at paths that no longer
                        # exist.
                        "docs/qa/TRIAGE.md")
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

# The database namespace. `wow-sync/databases` holds live data (gitignored), so
# a clean checkout has the directory absent or empty; the rule only has a
# subject on a host that has databases, and there it must not see a stub.
DB_ROOT = "wow-sync/databases"
DB_NAMESPACE = "wow-sync/databases/recipes/wow-forever-db"
DB_PATHS_MODULE = DB_NAMESPACE + "/db_paths.py"
# The five files db_paths resolves. The module itself is gitignored data, so
# those defaults are the only canonical set a fresh clone can know; when the
# module is present it is imported as well, so an env override is honoured.
CANONICAL_DB_DEFAULTS = (
    DB_NAMESPACE + "/wow_forever.db",
    DB_NAMESPACE + "/ah_cache.db",
    DB_NAMESPACE + "/verified_recipes.db",
    DB_NAMESPACE + "/wow_read.db",
    DB_NAMESPACE + "/tsm.db",
)
CANONICAL_ATTRS = ("KB_DB", "AH_DB", "VERIFIED_DB", "READ_DB", "TSM_DB")


# The owner's real name has two jobs, and they are two rules.
#
# `SUCCESSION.md` names him once, under "## Successor", in the handover's own
# voice: that is flavour, the archive saying who kept it. The gate REQUIRES it
# there and fails if it is removed or drifts out from under that heading.
#
# Every other surface a visitor reads says Douglas (the armory character,
# Douglas Falcon) or "the owner". A home path or an email address is exempt:
# a path is not a claim about identity.
REAL_NAME = re.compile(r"\bIan\b|\bIan's\b")
# A path or an address is not a claim about identity, and writing either one as a
# literal would trip `testing/portability.py`'s own "literal home path" rule, so
# they are matched by shape and removed before the name is looked for.
HOME_PATH = re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+")
EMAIL_ADDR = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+")
REVEAL_DOC = "SUCCESSION.md"
REVEAL_LINE = re.compile(r"My name is Ian\b")

PUBLIC_SURFACES = (
    "README.md", "AGENTS.md", "CONTRIBUTING.md",
    "wow-site/README.md", "wow-site/AGENTS.md", "wow-site/MODULE.md",
    "wow-site/view.py", "wow-site/content/about.toml",
)
# Every module's front-door doc is public too: a name in `wow-auction/AGENTS.md`
# ships with the repo exactly like the root one does.
PUBLIC_SURFACE_GLOBS = ("*/README.md", "*/AGENTS.md", "*/MODULE.md")


def check_reveal(violations, root):
    """`SUCCESSION.md` names him once, under Successor, or the flavour is gone."""
    text = read(root, REVEAL_DOC)
    if text is None:
        violations.append(f"{REVEAL_DOC}: reveal-missing: the handover file is gone")
        return
    matches = REVEAL_LINE.findall(text)
    if len(matches) != 1:
        violations.append(
            f"{REVEAL_DOC}: reveal-missing: the Successor section must name the "
            f"maintainer once, found {len(matches)}")
        return
    lines = text.splitlines()
    at = next(i for i, line in enumerate(lines) if REVEAL_LINE.search(line))
    heading = next((line for line in reversed(lines[:at]) if line.startswith("## ")), "")
    if heading.strip() != "## Successor":
        violations.append(
            f"{REVEAL_DOC}:{at + 1}: reveal-misplaced: the name sits under "
            f"{heading.strip() or 'no heading'!r}, not under '## Successor'")


def check_public_name(violations, root):
    rels = list(PUBLIC_SURFACES)
    for pattern in PUBLIC_SURFACE_GLOBS:
        rels += [str(path.relative_to(root)) for path in sorted(root.glob(pattern))]
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        rels += [str(path.relative_to(root)) for path in sorted(docs_dir.rglob("*.md"))]
    for rel in sorted(set(rels), key=str):
        text = read(root, rel)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if REAL_NAME.search(EMAIL_ADDR.sub("", HOME_PATH.sub("", line))):
                violations.append(
                    f"{rel}:{lineno}: public-name: names the owner 'Ian'; the "
                    f"public name is Douglas (Douglas Falcon)")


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


def canonical_db_paths(violations, root):
    """Absolute paths db_paths resolves, plus the documented defaults.

    The resolver is gitignored data: it exists on the host that holds the
    databases and never in a fresh clone. Importing it when present keeps the
    gate honest about an env override; the defaults are what it resolves
    otherwise, and the two sets are unioned so neither root is called a stub.
    """
    paths = {(root / rel).resolve() for rel in CANONICAL_DB_DEFAULTS}
    module = root / DB_PATHS_MODULE
    if not module.is_file():
        return paths
    try:
        spec = importlib.util.spec_from_file_location("docs_gate_db_paths", module)
        if spec is None or spec.loader is None:
            raise ImportError(f"no module spec for {module}")
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
    except Exception as exc:  # noqa: BLE001 - any failure means no answer
        violations.append(
            f"{DB_PATHS_MODULE}: db-paths-unimportable: the resolver is here but "
            f"cannot be imported ({type(exc).__name__}: {exc}); the gate cannot "
            f"name the canonical paths")
        return paths
    for attr in CANONICAL_ATTRS:
        value = getattr(loaded, attr, None)
        if value:
            paths.add(Path(value).resolve())
    return paths


def check_zero_byte_databases(violations, root):
    """A 0-byte .db outside the resolved paths is a trap, not a database.

    SQLite treats a zero-length file as a valid empty database, so every query
    answers "no rows". Nobody reading that answer can tell a wrong filename
    from an empty dataset: it reads as a data gap and sends the next agent to
    Wowhead. The stub named here is the exact failure this rule exists to stop.
    """
    base = root / DB_ROOT
    if not base.is_dir():
        return
    canonical = canonical_db_paths(violations, root)
    namespace = root / DB_NAMESPACE
    for path in sorted(base.rglob("*.db")):
        try:
            if not path.is_file() or path.stat().st_size != 0:
                continue
            resolved = path.resolve()
        except OSError:
            continue
        if resolved in canonical:
            # Canonical emptiness is a freshness/row problem:
            # read_model_status.py reports it with counts and age.
            continue
        rel = path.relative_to(root)
        same_name = sorted(p for p in canonical if p.name == path.name)
        if len(same_name) == 1:
            hint = f"the resolved file is {same_name[0]}"
        else:
            hint = f"the resolved databases live in {namespace}"
        violations.append(
            f"{rel}: zero-byte-stub: 0 bytes at a path db_paths does not "
            f"resolve; {hint}. An empty file answers every query with 'no "
            f"rows', so it reads as a data gap instead of a wrong path")


# The canonical-sentence registry: rule sentences that live in exactly one rule
# file, and the pointer each abbreviating file must carry. Data, not code,
# because a sentence edit and its registry entry are one change. Empty since
# WORKFLOW.md was retired on 2026-12-11; the self-test keeps the mechanism
# canaried so a future single-home rule is a data edit.
CANONICAL_REGISTRY = "testing/canonical-sentences.json"

CHANGELOG_TOOL = "testing/changelog.py"


def _normalise(text):
    """Lowercase, alphanumeric-token match: a bullet, a backtick or a line
    wrap must not be the difference between a restatement and a citation."""
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def check_canonical_sentences(violations, root):
    """A canonical workflow sentence has exactly one residence: its home.

    Two checks over `testing/canonical-sentences.json`:

      * each registered sentence appears in exactly one rule file — its home —
        so a restatement in a derived file is red here, not the seed of a
        divergent copy;
      * each derived file that abbreviates a topic carries the pointer the
        registry requires, so the one-line summary points at its owner instead
        of reading as the rule.

    A missing registry or unreadable JSON is refused rather than skipped: a
    gate that cannot find its own registry passes by finding nothing.
    """
    raw = read(root, CANONICAL_REGISTRY)
    if raw is None:
        violations.append(
            f"{CANONICAL_REGISTRY}: canonical-registry-missing: the single-home "
            f"registry is gone; the gate cannot check sentence residence")
        return
    try:
        registry = json.loads(raw)
    except ValueError as exc:
        violations.append(
            f"{CANONICAL_REGISTRY}: canonical-registry-json: not JSON ({exc})")
        return
    rule_files = registry.get("rule_files") or []
    texts = {}
    for rel in rule_files:
        text = read(root, rel)
        texts[rel] = _normalise(text if text is not None else "")
    for topic in registry.get("topics") or []:
        tid = topic.get("id", "?")
        home = topic.get("home", "?")
        where = topic.get("where", "?")
        for sentence in topic.get("sentences") or []:
            needle = _normalise(sentence)
            found = sorted(rel for rel in rule_files if needle in texts[rel])
            if home not in found:
                violations.append(
                    f"{home}: canonical-missing: the {tid!r} sentence is no "
                    f"longer in its home file ({home} {where}); restore it there "
                    f"or move the registry entry in the same change")
            for extra in found:
                if extra != home:
                    violations.append(
                        f"{extra}: canonical-duplicated: the {tid!r} sentence "
                        f"lives in {home} ({where}); a derived file keeps one "
                        f"line plus a pointer, never a restatement")
        for rel, pointer in sorted((topic.get("pointers") or {}).items()):
            text = read(root, rel)
            if text is None:
                continue
            if pointer not in text:
                violations.append(
                    f"{rel}: pointer-missing: abbreviates {tid!r} without the "
                    f"required pointer {pointer!r}; a one-line summary must "
                    f"point at its home ({home} {where})")


def check_changelog(violations, root):
    """Fragments and the assembled file, read by the tool that folds them.

    The check lives in `changelog.py` because that module owns the vocabulary
    and the fold; restating "Added / Changed / ..." here would be a second
    definition that drift can split. A tool that is missing is refused by name
    rather than skipped: a gate that cannot find its own parser passes by
    finding nothing.
    """
    module_path = Path(__file__).resolve().with_name("changelog.py")
    try:
        spec = importlib.util.spec_from_file_location(
            "docs_gate_changelog", module_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"no module spec for {module_path}")
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
    except Exception as exc:  # noqa: BLE001 - any failure means no answer
        violations.append(
            f"{CHANGELOG_TOOL}: changelog-unimportable: the fragment parser is "
            f"missing or cannot be imported ({type(exc).__name__}: {exc})")
        return
    for problem in loaded.check(root):
        violations.append(problem)


def check_wrapper_digest(violations, root):
    """The repin wrapper must expect the gatekeeper this tree actually ships.

    The wrapper refuses to run when the installed gatekeeper's digest is not the
    literal it carries, and its own header claims a gatekeeper change without a
    wrapper refresh "fails CI". On 2026-12-11 that claim was false: the wrapper
    expected a001679a… while both the repo and the installed gatekeeper hashed to
    6ff4d8d2…, so every agent that trusted the wrapper's verification was
    trusting a canary that had already failed. This is that check, in a file the
    pin leaves free to change.

    Absent either file the check stays silent: fixture trees and partial
    checkouts are not claims about the pair.
    """
    wrapper_rel = "testing/notthott-repin.wrapper.sh"
    gatekeeper_rel = "ops/trustgate/trustgate.py"
    wrapper = root / wrapper_rel
    gatekeeper = root / gatekeeper_rel
    if not (wrapper.is_file() and gatekeeper.is_file()):
        return
    declared = ""
    where = 1
    for lineno, line in enumerate(wrapper.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("EXPECTED_GATEKEEPER_SHA256="):
            declared = line.split("=", 1)[1].strip().strip('"')
            where = lineno
            break
    actual = hashlib.sha256(gatekeeper.read_bytes()).hexdigest()
    if declared != actual:
        violations.append(
            f"{wrapper_rel}:{where if declared else 1}: wrapper-digest: expects "
            f"{declared or 'no digest'}, the gatekeeper here is {actual}; the "
            f"wrapper and the gatekeeper are installed together or not at all")


def run_checks(root):
    violations = []
    texts = check_docs(violations, root)
    check_settings(violations, root)
    check_contract(violations, root, texts)
    check_attribution(violations, root)
    check_attribution_terms(violations, root)
    check_named_files(violations, root, texts)
    check_wrapper_digest(violations, root)
    check_changelog(violations, root)
    check_canonical_sentences(violations, root)
    check_zero_byte_databases(violations, root)
    check_public_name(violations, root)
    check_reveal(violations, root)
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
    "SUCCESSION.md": (
        "# Succession\n\n## Successor\n\nMy name is Ian. I'm a mage main, Human/US.\n\n"
        "## Rule for this file\n\nNo secrets, ever.\n"
    ),
    "wow-site/content/about.toml": (
        "character = \"douglas-falcon\"\n"
        "headline = \"I got tired of a million Wowhead searches.\"\n"
        "signature = \"— Doug\"\n"
    ),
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
        "- **Gates.** Quote `testing/docs_gate.py` after touching a rule.\n"
        "- The pin rule lives over there (WORKFLOW.md P5).\n"),
    "WORKFLOW.md": (
        "# Workflow — fixture\n\n"
        "P5. The fixture pin is written by one script and nothing else.\n"),
    "CONTRIBUTING.md": (
        "# Contributing — fixture\n\n"
        "The pin rule is one line here and lives over there (WORKFLOW.md P5).\n"),
    CANONICAL_REGISTRY: json.dumps({
        "rule_files": ["WORKFLOW.md", ".hermes.md", "CONTRIBUTING.md"],
        "topics": [{
            "id": "fixture-pin",
            "home": "WORKFLOW.md",
            "where": "P5",
            "sentences": [
                "The fixture pin is written by one script and nothing else."],
            "pointers": {".hermes.md": "WORKFLOW.md P5",
                         "CONTRIBUTING.md": "WORKFLOW.md P5"},
        }],
    }, indent=2) + "\n",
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
    # Rule docs added to RULE_DOCS need a green stand-in: the gate resolves the
    # paths they backtick against the fixture tree, not the host.
    "docs/qa/torture/LEDGER.md": (
        "# The torture ledger — fixture\n\n"
        "The probe is `testing/docs_gate.py`; its record is beside this file.\n"),
    "docs/qa/torture/IDENTITY.md": (
        "# Finding identity — fixture\n\n"
        "The probe is `testing/docs_gate.py`.\n"),
    "docs/comment-timeline.md": (
        "# The comment timeline — fixture\n\n"
        "The gate is `testing/docs_gate.py`.\n"),
    "docs/qa/TRIAGE.md": (
        "# Triage fixture\n\n"
        "The runner is `testing/triage.py`; its replay pins the cases in "
        "`testing/fixtures/triage/cases.json`.\n"),
    # The triage runbook names these two paths; the fixture tree holds a green
    # stand-in for each so the clean tree stays green and the planted rename in
    # the self-test has exactly one thing to break.
    "testing/triage.py": "# stand-in for the triage runner\n",
    "testing/fixtures/triage/cases.json": "[]\n",
    # The repin wrapper guards the gatekeeper's bytes with a literal digest.
    # `_clean_tree` rewrites the constant from the stand-in gatekeeper so the
    # clean tree is green by construction and the planted drift has one byte to
    # break; a stand-in pair written by hand would drift the moment either line
    # changed.
    "ops/trustgate/trustgate.py": "# stand-in for the root gatekeeper\n",
    "testing/notthott-repin.wrapper.sh": 'EXPECTED_GATEKEEPER_SHA256="' + "0" * 64 + '"\n',
    "CHANGELOG.md": (
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n"
        "- **A fixture entry.** It is here so the section exists.\n"),
    "changelog.d/README.md": "# fragments\n\nOne file per change.\n",
    "changelog.d/t_abc123-fixture.md": (
        "### Fixed\n\n- **A fixture fragment.** It proves the parser runs.\n"),
}


def _clean_tree(base):
    for rel, text in CLEAN.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    # Make the stand-in wrapper agree with the stand-in gatekeeper it ships with.
    wrapper = base / "testing/notthott-repin.wrapper.sh"
    gatekeeper = base / "ops/trustgate/trustgate.py"
    if wrapper.is_file() and gatekeeper.is_file():
        digest = hashlib.sha256(gatekeeper.read_bytes()).hexdigest()
        text = wrapper.read_text(encoding="utf-8")
        wrapper.write_text(
            re.sub(r"(?m)^EXPECTED_GATEKEEPER_SHA256=.*$",
                   f'EXPECTED_GATEKEEPER_SHA256="{digest}"', text),
            encoding="utf-8")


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
        ("the handover stops naming its successor", "SUCCESSION.md",
         lambda t: t.replace("My name is Ian.", "My name is [redacted]."),
         "reveal-missing"),
        ("the name drifts out of the Successor section", "SUCCESSION.md",
         lambda t: t.replace("## Successor\n\n", "## Notes\n\n"),
         "reveal-misplaced"),
        ("the real name in the owner's own about copy", "wow-site/content/about.toml",
         lambda t: t + '\nparagraphs = ["My name is Ian."]\n',
         "public-name"),
        ("the owner's real name on a public page", "AGENTS.md",
         lambda t: t + "\nMy name is Ian. I started this project.\n",
         "public-name"),
        ("the real name in a shipping comment", "wow-auction/AGENTS.md",
         lambda t: t + "\nThe words are Ian's, not this module's.\n",
         "public-name"),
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
        ("a fragment names a heading Keep a Changelog does not have",
         "changelog.d/t_abc123-fixture.md",
         lambda t: t.replace("### Fixed", "### Misc"),
         "fragment-heading"),
        ("the assembled changelog loses its Unreleased section", "CHANGELOG.md",
         lambda t: t.replace("## [Unreleased]", "## [Wip]"),
         "changelog-unreleased"),
        ("a local-run doc names a runner that is not in the tree", "RUNNING.md",
         lambda t: t.replace("testing/docs_gate.py",
                             "testing/missing_runner.py"),
         "path-missing"),
        ("the ledger contract names a probe that is not in the tree",
         "docs/qa/torture/LEDGER.md",
         lambda t: t.replace("testing/docs_gate.py",
                             "testing/missing_probe.py"),
         "path-missing"),
        ("the identity doc names a probe that is not in the tree",
         "docs/qa/torture/IDENTITY.md",
         lambda t: t.replace("testing/docs_gate.py",
                             "testing/missing_probe.py"),
         "path-missing"),
        ("the triage runbook names a runner that is not in the tree",
         "docs/qa/TRIAGE.md",
         lambda t: t.replace("testing/triage.py",
                             "testing/missing_triage.py"),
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
        ("a canonical workflow sentence restated in a derived rule file",
         ".hermes.md",
         lambda t: t + "\nThe fixture pin is written by one script and nothing else.\n",
         "canonical-duplicated"),
        ("a derived rule file drops its workflow pointer", "CONTRIBUTING.md",
         lambda t: t.replace("(WORKFLOW.md P5)", "(see the contract)"),
         "pointer-missing"),
        ("the repin wrapper expects a gatekeeper it no longer ships with",
         "testing/notthott-repin.wrapper.sh",
         lambda t: t.replace('EXPECTED_GATEKEEPER_SHA256="',
                             'EXPECTED_GATEKEEPER_SHA256="0'),
         "wrapper-digest"),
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

        # The database-stub canary. A 0-byte .db at a path nothing resolves is
        # the exact file that sent an agent to Wowhead: it must be red, named.
        stub_case = base / "db-stub"
        stub_case.mkdir()
        _clean_tree(stub_case)
        stub = stub_case / "wow-sync/databases/wow_read.db"
        stub.parent.mkdir(parents=True)
        stub.write_bytes(b"")
        found = _codes(run_checks(stub_case))
        hits = [code for path, code in found
                if path == "wow-sync/databases/wow_read.db"]
        if "zero-byte-stub" not in hits:
            print(f"SELFTEST FAIL - 0-byte stub db: expected 'zero-byte-stub' on "
                  f"the planted file, got {found}")
            failures += 1
        elif len(found) != 1:
            print(f"SELFTEST FAIL - 0-byte stub db: expected exactly one "
                  f"violation, got {found}")
            failures += 1

        # The exemption: the same emptiness at the canonical path is a freshness
        # problem for read_model_status.py, not a stub. If this goes red the
        # rule has started calling the real database a trap.
        canonical_case = base / "db-stub-canonical"
        canonical_case.mkdir()
        _clean_tree(canonical_case)
        canonical = (canonical_case / CANONICAL_DB_DEFAULTS[3])  # wow_read.db
        canonical.parent.mkdir(parents=True)
        canonical.write_bytes(b"")
        found = run_checks(canonical_case)
        if found:
            print(f"SELFTEST FAIL - an empty canonical db must be exempt, got "
                  f"{found}")
            failures += 1

    if failures:
        print(f"FAIL - {failures} self-test failure(s)")
        return 1
    print(f"PASS - clean tree green, every planted violation caught "
          f"({len(cases)} mutations, the terms and db-stub canaries)")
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
