#!/usr/bin/env python3
"""coverage_gate.py — every question the site answers is mapped, or recorded absent.

`docs/data-coverage.md` is the map from an intent to the tables and columns that
answer it, or to a recorded `no data` verdict with the reason. This gate is why
the map stays true:

  missing-row       an `ask.py` intent or a corpus family has no row;
  stale-row         a row names an intent or family neither one still has;
  duplicate-row     two rows for one intent;
  unknown-verdict   a verdict that is neither `mapped` nor `no data`;
  unrecorded        `mapped` with no table, or `no data` with no reason;
  unknown-table     a named table the committed client index does not hold;
  unknown-column    a named column that table does not have;
  no-table          a section with no table at all;
  intents-unreadable / families-unreadable / index-missing
                    the inputs the gate reads are absent or malformed.

`no data` is the point: it is a recorded state, and "the client has no table for
this" must read differently from "nobody wrote the row down".

`--self-test` plants each of those in a throwaway tree and requires the named
code to come back, so a gate that can only ever pass is caught here.

Run: python3 testing/coverage_gate.py
     python3 testing/coverage_gate.py --json
     python3 testing/coverage_gate.py --self-test
Exit 0 clean, 1 on any finding, 2 when the inputs cannot be read.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = "docs/data-coverage.md"
ASK = "wow-site/ask.py"
CORPUS = "testing/fixtures/question-corpus/questions.json"
INDEX = "wow-sync/databases/polestar/data/sources/client-tables/index.json"

SECTIONS = {"intents": "## Intents", "families": "## Corpus families"}
HEADER = ("id", "source", "client tables / columns", "verdict", "note")
VERDICTS = ("mapped", "no data")
MIN_REASON = 12
MERGE = re.compile(r"^[a-z][a-z0-9_-]*$")
REF = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)?$")
NOT_A_VERDICT = re.compile(r"(?i)^(?:n/?a|none|tbd|todo|\.\.\.)$")


class Unreadable(Exception):
    """An input the gate needs is absent or malformed."""


def finding(code, detail, subject=""):
    return {"code": code, "detail": detail, "subject": subject}


# ------------------------------------------------------------------ the inputs

def module_constants(tree):
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value, ast.Constant):
                    values[target.id] = node.value.value
    return values


def intents(root):
    """`ask.py`'s INTENTS, read from the source: name -> kind, menu included.

    Parsed rather than imported: the gate must answer for the file as committed,
    and importing the site module would run whatever it runs on import.
    """
    path = Path(root) / ASK
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        raise Unreadable(f"cannot read {ASK}: {exc}")
    constants = module_constants(tree)
    sequence = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "INTENTS"
                for target in node.targets):
            sequence = node.value
    if not isinstance(sequence, (ast.Tuple, ast.List)):
        raise Unreadable(f"{ASK} has no INTENTS tuple")
    found = {}
    for element in sequence.elts:
        if not isinstance(element, ast.Call) or getattr(element.func, "id", "") != "Intent":
            continue
        keywords = {keyword.arg: keyword.value for keyword in element.keywords}
        name_node = keywords.get("name")
        if isinstance(name_node, ast.Constant):
            name = str(name_node.value)
        elif isinstance(name_node, ast.Name) and name_node.id in constants:
            name = str(constants[name_node.id])
        else:
            raise Unreadable(f"{ASK}: an Intent's name is not a literal or a module constant")
        kind_node = keywords.get("kind")
        kind = kind_node.value if isinstance(kind_node, ast.Constant) else "query"
        found[name] = kind
    if not found:
        raise Unreadable(f"{ASK}: INTENTS holds no Intent")
    return found


def families(root):
    path = Path(root) / CORPUS
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise Unreadable(f"cannot read {CORPUS}: {exc}")
    names = {question.get("family") for question in document.get("questions") or []
             if question.get("family")}
    if not names:
        raise Unreadable(f"{CORPUS} names no family")
    return names


def client_tables(root):
    path = Path(root) / INDEX
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise Unreadable(f"cannot read {INDEX}: {exc}")
    tables = document.get("tables")
    if not isinstance(tables, dict) or not tables:
        raise Unreadable(f"{INDEX} holds no tables")
    return tables


# ------------------------------------------------------------------ the page

def section_rows(lines, heading):
    """The table under `heading`, as rows of cells; None when there is no table."""
    try:
        start = next(index for index, line in enumerate(lines)
                     if line.strip() == heading)
    except StopIteration:
        return None
    index = start + 1
    while index < len(lines) and not lines[index].lstrip().startswith("|"):
        if lines[index].startswith("## "):
            return None
        index += 1
    if index >= len(lines):
        return None
    rows = []
    while index < len(lines) and lines[index].lstrip().startswith("|"):
        line = lines[index].strip()
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        rows.append(cells)
        index += 1
    return rows


def read_doc(root):
    path = Path(root) / DOC
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise Unreadable(f"cannot read {DOC}: {exc}")
    return {name: section_rows(lines, heading) for name, heading in SECTIONS.items()}


def parse_refs(cell, findings, subject):
    refs = []
    if cell.strip().lower() == "no data":
        return refs
    for token in re.split(r"[,\s]+", cell.replace("`", " ")):
        token = token.strip().strip(".`")
        if not token:
            continue
        if not REF.match(token):
            findings.append(finding("unrecorded",
                                    f"unreadable table reference {token!r}",
                                    subject))
            continue
        refs.append(token)
    return refs


def audit(root):
    """Every finding the page earns. Raises Unreadable when an input is missing."""
    expected_intents = {name: kind for name, kind in intents(root).items()
                        if kind != "menu"}
    expected_families = families(root)
    tables = client_tables(root)
    doc = read_doc(root)
    findings = []
    counts = {}

    for section, expected in (("intents", expected_intents),
                              ("families", expected_families)):
        rows = doc[section]
        if rows is None:
            findings.append(finding("no-table",
                                    f"{DOC} has no table under {SECTIONS[section]!r}"))
            continue
        if rows and [cell.lower() for cell in rows[0]] != list(HEADER):
            findings.append(finding(
                "no-table",
                f"{SECTIONS[section]}: the header is {rows[0]}, not {list(HEADER)}"))
            rows = rows[1:]
        else:
            rows = rows[1:]
        seen = {}
        for cells in rows:
            if len(cells) != len(HEADER):
                findings.append(finding("no-table",
                                        f"{section}: {len(cells)} cells in {cells!r}"))
                continue
            if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                continue      # the markdown rule under the header
            subject = cells[0]
            name = subject.strip("`")
            label = "intent" if section == "intents" else "corpus family"
            if name in seen:
                findings.append(finding("duplicate-row",
                                        f"{name} has two rows", name))
            seen[name] = cells
            if name not in expected:
                findings.append(finding("stale-row",
                                        f"{name} is not a {label} any more", name))
                continue
            refs, verdict, note = cells[2], cells[3].strip().lower(), cells[4]
            if verdict not in VERDICTS:
                findings.append(finding("unknown-verdict",
                                        f"{name}: verdict {cells[3]!r} is not one of "
                                        f"{list(VERDICTS)}", name))
                continue
            if verdict == "no data":
                if refs.strip().lower() != "no data":
                    findings.append(finding(
                        "unrecorded",
                        f"{name}: no data, but the tables cell says {refs!r}", name))
                if len(note.strip()) < MIN_REASON or NOT_A_VERDICT.match(note.strip()):
                    findings.append(finding(
                        "unrecorded",
                        f"{name}: no data with no reason", name))
                continue
            parsed = parse_refs(refs, findings, name)
            if not parsed:
                findings.append(finding("unrecorded",
                                        f"{name}: mapped with no table", name))
            for ref in parsed:
                table, _, column = ref.partition(".")
                record = tables.get(table)
                if record is None:
                    findings.append(finding(
                        "unknown-table",
                        f"{name}: {table} is not a table in the client index", name))
                elif column and column not in record["columns"]:
                    findings.append(finding(
                        "unknown-column",
                        f"{name}: {table} has no column {column}", name))
        for name in sorted(set(expected) - set(seen)):
            findings.append(finding("missing-row",
                                    f"{name} has no row in {SECTIONS[section]}", name))
        counts[section] = len(seen)
    counts["expected_intents"] = len(expected_intents)
    counts["expected_families"] = len(expected_families)
    return findings, counts


def render(findings, counts):
    lines = [f"coverage: {counts.get('intents', 0)}/{counts.get('expected_intents', 0)} "
             f"intents, {counts.get('families', 0)}/{counts.get('expected_families', 0)} "
             f"corpus families"]
    for row in findings:
        subject = f" [{row['subject']}]" if row["subject"] else ""
        lines.append(f"  FAIL {row['code']}{subject}: {row['detail']}")
    lines.append("PASS — every intent and family is mapped or recorded absent"
                 if not findings else f"FAIL — {len(findings)} finding(s)")
    return "\n".join(lines)


# ------------------------------------------------------------------ self-test

GOOD_DOC = """# Coverage

## Intents

| id | source | client tables / columns | verdict | note |
|---|---|---|---|---|
| alpha | client | `ItemSparse.ID`, `ItemSparse.Name_lang` | mapped |  |
| beta | prose | no data | no data | Fixed prose; no dataset answers it. |

## Corpus families

| id | source | client tables / columns | verdict | note |
|---|---|---|---|---|
| route | route-model | no data | no data | The route model plans this; the client packs no routes. |
| economy | auction-snapshot | no data | no data | Prices come from the auction snapshot, not the client. |
"""

FIXTURE_ASK = '''\
MENU = "menu"
INTENTS = (
    Intent(name="alpha", capability="a", route="/a", slots=(), kind="query",
           examples=("alpha",)),
    Intent(name="beta", capability="b", route="/b", slots=(), kind="query",
           examples=("beta",)),
    Intent(name=MENU, capability=None, route=None, slots=(), kind="menu",
           examples=()),
)
'''

FIXTURE_CORPUS = {"questions": [{"id": "A01", "family": "route"},
                                {"id": "D01", "family": "economy"}]}
FIXTURE_INDEX = {"tables": {"ItemSparse": {"columns": ["ID", "Name_lang"],
                                           "filedata_id": 1, "rows": 2}}}


def plant(root):
    (root / "wow-site").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / CORPUS).parent.mkdir(parents=True)
    (root / INDEX).parent.mkdir(parents=True)
    (root / ASK).write_text(FIXTURE_ASK, encoding="utf-8")
    (root / CORPUS).write_text(json.dumps(FIXTURE_CORPUS), encoding="utf-8")
    (root / INDEX).write_text(json.dumps(FIXTURE_INDEX), encoding="utf-8")
    (root / DOC).write_text(GOOD_DOC, encoding="utf-8")


PLANTS = (
    ("a row deleted", "| alpha | client | `ItemSparse.ID`, `ItemSparse.Name_lang` "
     "| mapped |  |\n", "", "missing-row"),
    ("a verdict nobody defines", "| mapped |", "| sorta |", "unknown-verdict"),
    ("mapped with no table", "| alpha | client | `ItemSparse.ID`, "
     "`ItemSparse.Name_lang` | mapped |", "| alpha | client | no data | mapped |",
     "unrecorded"),
    ("no data with no reason", "| beta | prose | no data | no data | Fixed prose; "
     "no dataset answers it. |", "| beta | prose | no data | no data |  |",
     "unrecorded"),
    ("a table the client does not have", "`ItemSparse.ID`", "`Nope.ID`",
     "unknown-table"),
    ("a column the table does not have", "`ItemSparse.Name_lang`",
     "`ItemSparse.Nope`", "unknown-column"),
    ("a row for a family gone from the corpus", "| economy | auction-snapshot | "
     "no data | no data | Prices come from the auction snapshot, not the client. |",
     "| economy | auction-snapshot | no data | no data | Prices come from the "
     "auction snapshot, not the client. |\n| ghosts | prose | no data | no data | "
     "This family does not exist any more. |", "stale-row"),
    ("two rows for one intent", "| alpha | client | `ItemSparse.ID`, "
     "`ItemSparse.Name_lang` | mapped |  |",
     "| alpha | client | `ItemSparse.ID`, `ItemSparse.Name_lang` | mapped |  |\n"
     "| alpha | client | `ItemSparse.ID` | mapped |  |", "duplicate-row"),
    ("the families section removed", "## Corpus families", "## Families",
     "no-table"),
)


def self_test():
    checks = []
    tmp = Path(tempfile.mkdtemp(prefix="coverage-gate-"))
    try:
        root = tmp / "tree"
        plant(root)
        findings, counts = audit(root)
        if findings:
            raise AssertionError(f"the unplanted fixture is already red: {findings}")
        checks.append(f"a clean page passes ({counts['intents']} intents, "
                      f"{counts['families']} families)")
        for label, old, new, code in PLANTS:
            (root / DOC).write_text(GOOD_DOC, encoding="utf-8")
            text = (root / DOC).read_text(encoding="utf-8")
            if old not in text:
                raise AssertionError(f"cannot plant {label!r}: anchor moved")
            (root / DOC).write_text(text.replace(old, new, 1), encoding="utf-8")
            try:
                planted, _ = audit(root)
            except Unreadable as exc:
                raise AssertionError(f"{label}: the gate could not read the page: {exc}")
            codes = {row["code"] for row in planted}
            if code not in codes:
                raise AssertionError(f"{label}: expected {code}, got {sorted(codes)}")
            checks.append(f"{label} -> {code}")
        (root / DOC).write_text(GOOD_DOC, encoding="utf-8")
        (root / ASK).write_text("INTENTS = ()\n", encoding="utf-8")
        try:
            audit(root)
        except Unreadable:
            checks.append("an ask.py with no INTENTS is a named gap, not a pass")
        else:
            raise AssertionError("an empty INTENTS tuple passed the gate")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"PASS self-test: {len(checks)} checks, {len(PLANTS)} planted defects")
    for line in checks:
        print(f"  - {line}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="coverage of intents and corpus families")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true", dest="self_test")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        findings, counts = audit(Path(args.root))
    except Unreadable as exc:
        print(f"coverage: cannot answer — {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"findings": findings, "counts": counts}, indent=2,
                         sort_keys=True))
    else:
        print(render(findings, counts))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
